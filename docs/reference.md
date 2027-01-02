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
- [attachments](#attachments)
- [form](#form)
- [pii](#pii)
- [redact](#redact)
- [merge, split, rotate, pages](#merge-split-rotate-pages)
- [compress](#compress)
- [encrypt, decrypt](#encrypt-decrypt)
- [tag](#tag)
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
pdfblood read     FILE [--pages SPEC] [--find WORDS] [--max-bytes N] [--links web|all|none] [--no-emphasis]
pdfblood text     FILE... [--pages SPEC] [--json|--jsonl] [--layout] [--crop BOX] [--set name=value]...
pdfblood words    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]...
pdfblood tables   FILE... [--pages SPEC] [--json|--jsonl|--csv] [--strategy NAME] [--crop BOX] [--set name=value]...
pdfblood chars    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX]
pdfblood markdown FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX] [--set name=value]... [--links web|all|none] [--no-emphasis]
pdfblood links    FILE... [--pages SPEC] [--json|--jsonl] [--crop BOX]
pdfblood inspect  FILE... [--pages SPEC] [--json|--jsonl] [--look]
pdfblood info     FILE... [--jsonl]
pdfblood images   FILE... -o DIR [--pages SPEC] [--min-size N|WxH] [--force] [--json|--jsonl]
pdfblood attachments FILE... [-o DIR] [--force] [--json]
pdfblood attachments FILE -o - --json
pdfblood pii      FILE... [--profile hipaa|court|all] [--types LIST] [--text WORDS]... [--text-file FILE] [--no-heading] [--sure LEVEL] [--strict] [--show] [--pages SPEC] [--json|--jsonl]
pdfblood form     FILE [--json]
pdfblood form     FILE [--set NAME=VALUE]... [--fill DATA.json] [--font FILE.ttf] [--flatten] -o OUT [--force] [--json]
pdfblood redact   FILE [--text WORDS]... [--text-file FILE] [--no-heading] [--profile hipaa|court|all] [--types LIST] [--sure LEVEL] [--strict] [--from FINDS.json] [--area PAGE:BOX]... [--mark black|label|WORD] [--keep-last N] [--keep-places] -o OUT|--dry-run [--draft FILE] [--force] [--json]
pdfblood merge    FILE [--pages SPEC] FILE [--pages SPEC]... -o OUT [--force] [--json]
pdfblood split    FILE -o DIR [--every N|--ranges SPEC|--bookmarks] [--pages SPEC] [--force] [--json]
pdfblood rotate   FILE --by 90|180|270 [--pages SPEC] -o OUT [--force] [--json]
pdfblood pages    FILE --keep SPEC|--drop SPEC -o OUT [--force] [--json]
pdfblood compress FILE... -o OUT|DIR [--for screen|print|archive] [--max-size SIZE] [--dry-run] [--decrypt] [--break-signatures] [--password-file FILE] [--whole] [--force] [--json]
pdfblood encrypt  FILE... -o OUT|DIR [--password-file FILE] [--owner-password-file FILE] [--allow LIST] [--break-signatures] [--whole] [--force] [--json]
pdfblood decrypt  FILE... -o OUT|DIR [--password-file FILE] [--break-signatures] [--whole] [--force] [--json]
pdfblood tag      FILE [--json]
pdfblood tag      FILE... -o OUT|DIR [--alt N=TEXT]... [--answers DATA.json] [--title TEXT] [--lang LANGUAGE] [--draft FILE] [--replace] [--break-signatures] [--password-file FILE] [--force] [--json]
pdfblood from-html FILE.html -o OUT.pdf [--paper SIZE] [--landscape] [--margin LENGTHS] [--scale N] [--header FILE] [--footer FILE] [--base DIR] [--allow DIR]... [--tagged] [--pdf-ua] [--pdf-a 2b|2u|2a|3b|3u|3a] [--invoice FILE.xml [--draft FILE]] [--attach FILE [--attach-name NAME] [--attach-type TYPE] [--attach-relation WORD]]... [--whole] [--force] [--json]
pdfblood completions bash|zsh|fish|powershell
pdfblood --licenses | --version | --help
```

- `FILE` is a PDF, a directory (its `.pdf` files by name; `--recursive` goes further down) or `-` for standard input,
  which can be named once. In a directory, a `.pdf` name that is not a regular file is reported, not opened, and links
  to directories are not followed (which is said).
- **A pipe ends in the same way when all of a file was sent and when its sender was ended in the middle.** pdfblood cannot tell the two apart by itself: it takes the part for a damaged file, and with `--force` what
  it makes of it takes the place of an older file. Who sends a file can say what is to come, before the command: `pdfblood --stdin-bytes 10394130 rotate - --by 90 -o out.pdf` takes exactly so many bytes (lines with
  [passwords](#encrypt-decrypt) before them do not count). Several things can come one behind the other, each with its length: first the list of `--text-file -`, then that of `--from -`, then the PDF, as in
  `cat names.txt chart.pdf | pdfblood --stdin-bytes 412,88213 redact - --text-file - -o clean.pdf`. If less or more comes than they say together, nothing is written. When the length is not known beforehand, `--stdin-end WORD` waits for a word behind the file, which is not part of it. Choose one that no PDF holds, and not `%%EOF`:
  `(curl -f https://example.com/a.pdf && echo all-of-it) | pdfblood --stdin-end all-of-it rotate - --by 90 -o out.pdf`. If less or more comes, or no such word, the status is 3 and nothing is written.
  The libraries for [Node.js](node.md) and [Python](python.md) always say the length. A version of pdfblood that does not know these options refuses the command.
- In output and messages, control characters and bytes that are not UTF-8 in a file name are written `\xHH`, and a
  backslash is doubled (not on Windows), so that two files never look alike.
- `--jobs N` reads several files at the same time (default: the CPU count, at most 8). The output is always in input
  order and does not depend on `N`. For `text` and `markdown` it is also the number of threads, at most 3, that read the pages of one file from 8 pages on when it is the only one. That takes
  1.6 to 1.7 times the memory; `--jobs 1` takes the least. Standard input and what can be read only once, such as a named pipe, are read by one thread, and so is a file with pages that are made to fill the memory.
- `--max-memory SIZE` ends the work on a file that takes more: status 6 when pages are read, and 4, with nothing written, when a file is made. It is looked at every few milliseconds, so what grows fast gets somewhat
  above it before it ends. With 64 MB, a page of 300,000 words got to 82 MB on several processors and to 113 MB on a single one. The limit of a container (`docker run --memory`) is not known to pdfblood: give a
  `--max-memory` that leaves some 50 MB below it. More in [robustness.md](robustness.md).
- From 4 MB on, a file is read without the insides of its pictures when what is asked for does not need them, so the text of an album of 64 MB takes 12 MB of memory. A damaged file is read whole, and so is
  standard input. When such a file is written to while it is read, the work on it ends with status 3 and `the file changed while it was read`; pages that are out by then belong to the file as it was.
- `SPEC` is `1,3-5,8-`; `z` or `end` is the last page. `BOX` is `x0,top,x1,bottom` in output coordinates.
- `--set` takes pdfplumber's setting names (`x_tolerance`, `snap_tolerance`, `vertical_strategy`, `text_layout`, ...).
- With `PDFBLOOD_ATTENDED=1` in the environment pdfblood ends as soon as nobody reads its standard output any more, also when it writes to a file, and takes away what is not complete. A program that starts it and
  waits for it sets this, as the libraries do; without it a file is made whoever listens.
- A password is read from the environment variable `PDFBLOOD_PASSWORD`. All commands but `from-html` take `--password-file FILE` too, the first
  line of a file; `compress`, `encrypt`, `decrypt` and `tag` can also ask for it on a terminal. No command takes one as an argument, which other programs can see.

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
them with their pages, and the pages that say most about them whole when they are short, unless all matches of a page are rows of tables. It looks at the words that a reader sees, not at the
targets of links, and the lines are given without them; [links](#links) has these. When no line has the words as
given, the closest lines are shown and said to be that. A row of a table comes whole, with what it needs to be understood: the two lines
over the table, which can hold its unit, and the rows of its head. A first row with amounts or dates like the row under it, and that of a table of words, is said to be the first row and no more.
When the table seems to have begun on an earlier page, that is said, and its beginning there is shown. Matches in text that cannot be seen on the page are counted, not shown.

Pages that need OCR are named in the first lines and where they stand; a page of which nothing was read says so where its text would be. When `--find` has no match, it
says which pages nobody has searched. The pictures of the pages that are printed are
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

`text`, `words`, `markdown` and `tables` say on standard error which pages are pictures without text, or with no more than a stamp or a page number over them, in one line for each file
(`note: pages 1-2: a picture with no text or a few words over it: what else it shows may be missing from the output`), and leave the status at 0: without it such a page would look like a blank one, of which nothing is said. `inspect` tells more about these pages.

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
| 4 | not a readable PDF, or too big; or something is missing and `--whole` was asked for |
| 5 | encrypted and not opened |
| 6 | the run finished but something is missing |
| 7 | pdfblood itself failed on a file: a fault to report; the other files were read |

`compress`, `encrypt`, `decrypt` and `from-html` take **`--whole`**: when something is damaged or missing, such as a picture of a page, nothing is written, an older file at `-o` stays, and the status is 4. Without it there is a file with the rest, and the status is 6.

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
| `map-by-code` | the character map of a composite font goes by the codes in the text, as ISO 32000 says, and not by the numbers of the glyphs; where it plainly was written by the latter, it is read so |
| `font-program` | where the file does not say which characters a font has: the codes of its own program count, and names or numbers of glyphs in a known order, but only when the widths of ten letters and more bear it out. What nobody can tell stays `(cid:N)` |
| `cmap-resync` | a byte that breaks a multibyte code starts the next one instead of being dropped with it |
| `one-byte-maps` | character maps that write one byte for a character, or the ends of a range in different lengths, are read |
| `inline-images` | an image inside the content ends where its size or its filter says, so what follows is not lost |
| `braces` | a stray `{` in the content of a page is skipped by itself, and reported; pdfplumber leaves out all up to the next `}` |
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
- A currency goes with its amount, before or after it: a sign, an ISO 4217 code (`USD 27,300.00`), `US$`, `Rs.`, `kr`.
  Set in a column of its own it stays one. The dots that lead from a label to its figure are left out.
- Paragraphs in columns, lists of contents, numbered lists set in columns, charts, frames around text and grids of one
  column are not tables. Blank rows and columns of a drawn form are not all kept.
- Tables on a page whose text runs up or down are read as the page is meant to be held.
- A table that goes on from the last one of the page before is a table of its own that says so: `(continues page 1
  table 1)` in plain output, `"continues_page"` in JSON, a note on standard error with `--csv`. Nothing is joined.
- What lies wholly beyond the edges of the page is not looked at; `text` still gives it.

`--strategy lines` finds only what rules enclose, and `lines_strict`, `text` and `explicit` work as in pdfplumber, as
do `vertical_strategy` and `horizontal_strategy` with `--set`. Without `--compat pdfplumber` a boundary that `text`
would draw through a word is dropped, and one that would cut cells of several words goes to where the longest begins,
unless half the page is prose. A page with more rules, words or cells than `auto` can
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
`images` counts the pictures that the page shows by themselves. `images_not_counted` has those that a pattern paints, and those on layers that are off:
nobody looked at them for `kind` and `needs_ocr`.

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

A title that stands over all columns of a table is written above it, so that the first row names the columns; `tables` keeps it as a row. It stays in the table where the row under it holds figures other than years or begins with its number, and where it is itself a figure and no year, or a question with its answer.
Where figures come right under it, it stays the first row.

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

Bold and italic text is written `**bold**`, `*italic*` and `***both***`, here and in `read`; `--no-emphasis` leaves the stars out, and then the page is the
same but for them. Text is bold or italic by the name and the descriptor of its font, when its letters are filled and stroked or drawn twice, and when
the page itself slants them.

- Only what differs from the text around it: no headings, no first row of a table, no paragraph that is all bold, no column or sum of a table in bold,
  and nothing on a page that is two thirds bold. One line that is all bold and is no heading is a label or a small title, and has stars unless the
  text before or after it is all bold too.
- One italic letter alone is a name in a formula and has none, and so have the fonts for formulas.
- A star or a backtick of the text itself has a backslash before it in a paragraph with bold or italic text.

On 1,000 public files the stars add 2 % to the tokens of the Markdown; to half of the files less than 0.2 %, to one in ten more than 2 %.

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

## attachments

```sh
pdfblood attachments invoice.pdf                     # factur-x.xml, 6184 bytes, invoice, EN 16931
pdfblood attachments invoice.pdf -o files            # files/factur-x.xml
pdfblood attachments a.pdf b.pdf -o files --json     # files/a-factur-x.xml, files/b-factur-x.xml
```

Lists the files inside a PDF: those that the document names, those that belong to it or to a page, and those pinned to a page as notes. With `-o` they are written into
a directory. Nothing is opened or run.

Outside, a file has the letters from A to Z, figures, `-` and `.` of its own name, and `_` for everything else; folders in the name do not count, no name begins with a dash or a dot, one of which nothing is left is `file`, and a second file of the same name gets `-2`.
Files that are there already are replaced only with `--force`. `--json` gives `name` (as the PDF has it), `file_name` (the one outside), `type`, `relation`, `description`, `invoice` (the profile, when it is an electronic
invoice that pdfblood reads), `path`, `page` (`null` for the whole document), `bytes` and `whole` (`false` when it is damaged, or when the PDF names it and its data is missing;
the status is then 6). At most 100,000 files are listed; an error says when there are more.

`-o - --json` hands the files to another program without a disk: for each one a line of JSON, as above, and right behind its line feed as many bytes as its `bytes` says.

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

## pii

```sh
pdfblood pii chart.pdf                               # one line for each find: place, type, value, how sure, why
pdfblood pii chart.pdf --profile hipaa --json > finds.json
pdfblood pii filing.pdf --profile court --types ssn,birth_date
pdfblood pii filing.pdf --text-file names.txt        # one name on each line; - is standard input
```

Lists the personal data in a file. The rules and the profiles are made for papers of the United States in English; for papers of other countries or in other languages [give a list of the names and numbers](#text-names), or use [`--strict`](#strict). Everything happens on this computer: no network, no log, no
temporary file. Values are shown half hidden (`***-**-6789`); `--show` shows them as they are. It helps a person who checks a file and does not
take that person's place: it misses things, and takes some for what they are not. Nothing it says means that a file meets a law.

**Options**

| | |
|---|---|
| `--profile NAME` | `all` (default), `hipaa` or `court`: which types, and what of them may stay; see below |
| `--types LIST` | only these, and what was found under another type and may be one of them: a number in the form of a Social Security number under any label, the name of a minor for `name`, numbers of offices for one another. They keep the type that they were found as, are `low` and have `"may_be_asked_for": true`; `redact` takes the first two and those of type `id`, and leaves the rest: `ssn`, `itin`, `atin`, `ein`, `card`, `account`, `routing`, `iban`, `medicare`, `medicaid`, `health_plan`, `mrn`, `npi`, `dea`, `license`, `driver_license`, `passport`, `green_card`, `visa`, `mrz`, `vin`, `plate`, `device`, `birth_date`, `date`, `age`, `name`, `minor`, `address`, `phone`, `fax`, `email`, `url`, `ip`, `mac`, `id`. Other usual names, such as `dob` or `credit_card`, work too, `national_id` (or `dni`, `nie`, `nif`) |
| `--text WORDS` | a name or other words to find as well, in all the forms in which [redact](#redact) takes them; can be given again. What is given so stays in the history of the shell: `--text-file FILE`, with one on each line, or `-` for standard input, does not |
| `--sure LEVEL` | the least that is listed: `low`, `medium` (default) or `high`. The rest is counted. With `--profile hipaa` and without this option guesses are taken too on pages that are clearly about people, see [below](#guesses) |
| `--strict` | all that `--sure low` lists, and on every page also everything that [nothing explains](#strict), a word by itself as well: for whoever gives a paper away and would rather lose a number too many |
| `--show` | values whole |
| `--pages SPEC` | only these pages, and of the rest of the file only what belongs to them |

**What tells a value**

- *A check digit*: cards (known networks, Luhn), routing numbers, NPI, DEA, VIN, IBAN, and the lines at the foot of passports, visas and identity cards. A wrong
  check digit after a clear label is still listed, and said.
- *The form and the words beside it*: a label before it, over it, at the left of its row, at the head of its column (also when the table goes on on the next page), or that of a form
  field. Heads of columns are read with their usual short forms (`Pt`, `Acct`, `Mbr`), over two or three lines, and with two things in one head (`DL #/State`). Numbers that every office forms in its own way (accounts, records, licences, plates, serial numbers) are found by their label.
  The formats of the driver's licences of each state are not checked.
- Social Security numbers that are never given are not listed; an SSN without a label counts when it is written with dashes, also behind a label for a file, a case or the like; behind one for a bulletin, a part, a form or a section it is a guess. Nine figures without dashes that can be one, on the line of a name and a birth date, or of a name on a page about people, get the type `id`; elsewhere on such a page they are a guess.
- *The rest of its column*: where most cells of a column have a right check digit for a routing number or an NPI, or are names, the column needs no head.
- *A column that no rule knows*: codes of letters and figures or of one length, no two alike, each on the line of a name or a birth date, are numbers of these persons, whatever the head says. Nobody can tell
  from that whether they are licences, plans or passports: they get the type `id`, `medium`, or `low` where they are figures alone under a head that says nothing, or numbers of employees or customers on a page that says nothing else of these people. A head for something else (order, invoice, lot, room, case and the like)
  keeps its column out. Such columns are named in lines of type `column`. In the same way first names by themselves under one another, each beside a surname or a birth date, are found as names or minors.
- *A column that was read in part*: where most of a column are names, or numbers of one kind, the rest of it goes with them. Under a head for a day (`Effective Date`, `TERM DT`) every way to write one counts, such as `031426`, `03/2026` or `March 14`.
- *A table that nothing known supports*, because its heads are in another language or a code and no list has the names: words with capitals beside birth dates, Social Security numbers or e-mail addresses are names; without them they are
  guesses (`low`), and the page is named as one where a person has to look. The usual heads for names and birth dates are also known in Spanish, French, Italian, German, Portuguese, Dutch, Polish and the Nordic languages.
- Dates count when a label says whose they are (birth, admission, discharge, death, service and the like), and all full dates on a page that has a number, a birth date or the like of a person; with `hipaa`
  also those of a column beside names, and every other full date is listed as `low`. Ages count from 90.
- What a label told is looked for in the rest of the file, where nothing announces it: numbers of five digits and more, telephones and addresses however they are divided, and a birth date in any spelling. Such a find has
  `"repeats": true`.
- A value that is written together with something else (`412-55-7093-01`, `DOB: 03/14/1961/M`) counts up to the sign between them, `medium` after its label; an SSN without a label is a guess then.
- A number ends with its line, unless a dash at the end of the line says that it goes on: what stands under a record number is something else.
- Exports are read as well: heads without blanks (`SUBSCRNBR`, `dateOfBirth`), lines with a comma, a stroke or another sign between the fields, the segments of X12 (`NM1*IL*1*...`) and HL7 (`PID|1|...`), lists of travelers in EDIFACT,
  records whose fields have fixed places and touch, listings of a record by the names of its fields (`OWNER-TAXID 270-278 ...`), and the elements of DICOM (`(0010,0010) PN [...]`). A segment or a record that goes on in the next line is read as one.
- Addresses with the code before the town (`Dorpsstraat 12, 3511 AB Utrecht`) or without a state (`5438 S Ridgeline St, Albany 31705`) are found by their form as well.
- *Rows and boxes*: a day beside an age that it fits (`84 M 25JUL42` in a paper of 2026) is a birth date, and what stands before it a name. Figures in boxes of their own are read as one number or day. The short boxes between two parts of a name or an address (the initial, the state, the flat) go with them. A column of numbers that
  a line of other things parts goes on after it where side and form are the same. A name after or before a word for a relative (`his wife ...`, `(sister, ...)`) is found, and so are the last figures of an account (`account ending in 5794`).
- *Parts with signs between them*: an address or a name over the fields of an export (`"760 FERRY ST","KEARNY","NJ"`, `JAHANGIRI*AZADEH`) is one find. First names in a column beside surnames, children under a head for students, and telephones without an area among others with one are found with their column.
- *What kind a number is*: the numbers of a case or claim, of an employee, a student or a badge, and of a member of an airline's club get the type `id`; those of a customer stay `account`. A licence is one to drive only on a page
  about drivers or births, and one to work where the page names licensees or a board that renews. Where a label fits two kinds and the page does not tell which (`ID No.`, `CIN`), or only the form speaks (`A98045319` on a page that says nothing of immigration), the type is `id`.
  A number that is a Social Security number elsewhere in the file is one everywhere.
- *Numbers that lead to a person*: on a page with at least three finds that only people have, or two heads for such, a number beside or under `Case No.`, `Docket No.`, `Citation No.`, `Ticket No.` or `Membership No.` is an `id`, `medium`, and so are the six letters and figures beside
  `Record locator` or `Booking ref.` on any page about people. Elsewhere such a number is a guess or left out.
- *Birth dates that nothing announces*: a day right after a name in line after line, where the years lie at least 15 apart and at least half are those of grown people, unless the page speaks of seniority or service; the days after the names of children under a label for them; and a day at least 12 years before the paper right beside a Social Security number.
- *Other forms of names*: `Roe, Jane, Ann` under a head for the last, first and middle name, `ROE/JANE` on a paper about flights, a second name in brackets or after `fmly`, `fka` or `nee`, and `ROE,BOY` for a child without a name yet.
- *Names that the form of a line tells*: whoever speaks, before a colon and behind a day or a time in line after line (`[11/02/26, 10:19] Quillon Vexmoor: hi`), or a first name and surname of the census before a colon in three lines; a surname in capitals over a first name before a birth date; the words of the lines at the foot of a passport elsewhere on its page.
  A number behind a label for a person changes nothing (`Parent/Guardian 2`).
- *Names in small letters*: behind a label that asks for a name (`Name: john smith`, `First name:`, `Patient:`, `Nombre:`) the name can be written small, also when no list has it. Ordinary words there (`Name: previous page`) are none.
- *Days without a year*, with `hipaa` only: `On September 14 he walked`, `September 24 at 2:15 pm`, `14 de septiembre`, on pages about a person. That rule counts all parts of a date but the year. A month alone is not taken.
- *Papers of Spain*, a closed list: DNI, NIE and NIF, `high` where the letter belongs to the number, and the number of the Seguridad Social with its two check digits, all of type `national_id`; telephones of nine figures behind `Teléfono`, `Tel.` or `Móvil` (`phone`); what stands behind `historia clínica` (`mrn`), `tarjeta sanitaria` (`health_plan`) and `póliza` (`account`); and names behind `D.` and `D.ª`. The profiles take them as they take a Social Security number and the rest.
- *Short signs before a number*: `S/N`, a state with `DL` (`NVDL 5671928938`), a word for a vehicle with a state (`VEH NV 745-DGE`).
- Values are put together again over the end of a line, over cells and tabs, from the boxes of a form, from letters drawn one by one, and with any kind of blank or dash.

**Names** follow no rule, and there is no language model in the program. A name is taken from places that say so: labels (`Patient:`), form fields,
`Dear Mr.`, the lines under a letter, `/s/`, the parties at the head of a case, an author in the metadata, the line over a postal address or a telephone number, and words like the e-mail
address beside them; and from lines and columns that hold nothing but names, which lists of names help to tell: first names of the US census of 1990 and of children born in New York City since 2011, and the 20,000 most usual surnames of the census of 2010. From there it is followed through the whole file: in full either way round, with initials, in capitals, cut at the end of a line, and the surname alone.
A surname that is also a word (`Brown`, `May`), a surname that only a doubtful place gave, a first name alone, and a name whose words the file also writes in small letters, each by itself, are `low`. Behind a label or a title a name of a person stays one whatever the file writes small, and `jane roe` in small letters goes with `Jane Roe`. But in a file with numbers or birth
dates of persons a surname or a first name alone is taken for the person that has it. What is `low` is only counted, and `redact` leaves it where it is, unless `--sure low` or, on [some pages](#guesses), `--profile hipaa` asks for it.

Where a table has a column for surnames and one for first names, both are taken in every row, whatever words they are. The words beside each name are looked at once more: initials, `Jr.`, the other half of a double surname, `de la` and `van der`, and first names and surnames of the lists go with it. Where a word only may be a part of it, the find says so
(`may be a part of a longer name`).

A file of 20 pages and more without a number of a person is read as a report: a value that stands at the same place of page after page is its running head there, and is listed once.

<a id="text-names"></a>**A name in a sentence is found only when lists of names know it**: a first name and a surname that are no other words, with nothing beside them that makes a street, a firm or a place of them; on a page about
a person one of the two is enough. `my neighbour Hiroshi, who called` and names that the lists do not have are missed. Whoever knows the names, a person or an agent that has read the file, gives
them, one on each line, and they are found in all the forms in which `redact` takes them. Given texts that are nowhere are told by their numbers, and so are names that may be meant and that only a person can judge:

```sh
pdfblood text letter.pdf                                   # read it, and note who is named
pdfblood pii letter.pdf --text-file names.txt              # or: ... | pdfblood pii letter.pdf --text-file -
```

A name is that of a minor where the file says so (`minor child:`, `Jane Roe, a minor`), under the head of a list of pupils or children, and beside an age, a grade or a birth date of less than 18 years ago. All names are proposals.

**Where it looks**: the pages, with text that is invisible, outside the page or on layers that are off; values and defaults of form fields; notes, bookmarks, the information
dictionary and XMP; alternate text and ActualText; links and scripts; attached files that are text; and every other string that the catalog leads to. Scans, all pictures in which a word has room
(24 by 6 points) and attached files of other kinds are listed as `unread`: their text cannot be read here, and a person has to look.

**Where a person has to look.** On a page about persons, and in doubt every page with a person or a label for one is such, each number, day and word ends as one of four things: in a find, a guess, explained, or unexplained. What is explained is harmless by its form (an amount, a time, a measure, a span
of years, fewer than five figures), by the word before it (a section of a law, a form, a page), by its label or the head of its column (a price, a quantity, a version, a catalogue number), or because the word is one of the language, of forms, of a state or of an organisation that the paper names. What is not gets a line of type `look`,
the page with most of it first:

```
page 3	look			41 numbers and 12 words that may be personal data and are in no find
```

A guess that is left out and that something explains, such as a number under the head `Model`, is not among them: the note on less sure finds counts it. A row of words is one place, and with two commas or more each piece is one. With `--json` each entry of `look` has `page`, `numbers`, `words` and the `boxes` of their places. The words of the language are those that the [Code of Federal Regulations](https://www.govinfo.gov/bulkdata/CFR/2025/) writes in small letters.

<a id="beyond"></a>**A page that the rules do not reach** is named in a warning, and has `"beyond_rules"` in its entry of `look`; `redact` with `--profile` or `--types` writes the file, says the same and ends with status 6. It is one of two kinds:

- `"language"`: the page is not in English, and has four numbers and names or more that are in no find. Of the different words in small letters on a page in English the list of the language has nine in ten, in Spanish, French or German a quarter to a half; under three in five is another language. A page with fewer than fifteen such words says nothing about its language.
- `"many"`: a hundred numbers and names or more are in no find.

What helps is a list of the names and numbers with `--text-file`, or `--strict`.

A column of numbers of type `id` is named by its head, so that a person can tell what it is:

```
page 1	column			24 numbers of persons under "Oper. Cred."
```

<a id="guesses"></a>**On a page about people what no rule took is listed as well.** A page is about people when it has three finds that only people have (a birth date, a licence, a record number and the like) or three others that are sure, a list of five names, or heads for two such things. There every number of five digits and more, every
date and every word that looks like a name gets a line of its own when `--sure low` is given: `id`, `date` or `name`, `low`, with the reason `no rule knows it, on a page about people`; nine figures that can be a Social Security number are `ssn`. Where a label says that it is something else, such as a confirmation number, the reason names the label; so does what stands after or under a label for a thing (a lot, a model, an invoice, a trace number, an asset tag), which the line of type `look` does not count. What a rule had and took out again, and what stands after a clear label and has not its form (`SSN: 912-45-6789`), is a guess too, and its reason says so. From 20,000 such places on a page on the rest is left out, with an error and status 6. On a page that lists literature no names are guessed. Numbers of cases, files and requests are among them, also where a label names them; `--profile court` leaves them alone unless `--sure low` is given. Most of these guesses are nobody's: they are what the
program is not sure of, for a person who checks.

With `--profile hipaa`, in `pii` and in `redact`, such guesses are taken without being asked for, on pages with three finds that only people have, with heads for two such things, or with names, an address or telephone and an NPI. What a label says to be something else is not among them. On 4,756 public pages that makes 41 finds more among 57,800. `--sure medium` leaves them out, `--sure low` takes them on all pages.

With `--sure low` everything that is unexplained and is a number, a day or a name of two words is listed as well, with the reason `nothing says that it is harmless`; numbers get the type `unknown` there. A single word is only counted. `redact` names the same pages for what it leaves.
A page without such a line can still have a miss: a name that is a word of the language as well, or a number of few digits.

<a id="strict"></a>**`--strict` turns the question round**: what is not known to be harmless goes. It lists everything that `--sure low` lists, whatever `--sure` says, and adds what nothing explains, single words as well. It searches every page, also those about nobody and all of a long file, and form fields, notes, bookmarks, tags and attached texts. A find keeps its type; what has none is `unknown`, `low`, with the reason `nothing says that it is harmless`. It is meant for papers that print codes, or
nothing, in place of heads, where no rule can tell whose number it is. Amounts, times, measures, small numbers, sections of laws, numbers of forms, words of the language and names of organisations stay, so that the page can still be read, unless a rule has a guess for them. Papers about nobody and papers in other languages than English lose much with it.

With `--strict` there are no lines of type `look`. Lines of type `kept` say what stays on each page and why, the largest group first, so that a person can look over what the option takes for harmless:

```
page 3	kept			14 numbers kept as amounts, measures or times; 3 words kept as words of the language; 1 word kept as short forms
```

Counted are numbers and codes of three signs and more, and words with a capital that a census has for a name or that no list knows; other words of the language and the words of labels are not. With `--json` the key `kept` has for each page its `groups`, each with `numbers` or `words`, `kept_as` and the `boxes` of their places, 2,000 at most.

What stays: numbers of fewer than five figures, codes of fewer than five letters and figures, names of three or four letters that no list knows (`Ulv`), names in small letters by themselves, and names that are words of the language and stand where no name is expected (`Then Baker left`). With `--profile court` words by themselves stay, since that rule asks for the names of minors only.

**Profiles**, after the official texts as read on 28 December 2026. They are made for papers of the United States in English. For others give a list with `--text-file`, or use `--strict`: a page in another language is [named](#beyond), and `redact` ends with status 6.

- `hipaa`: the identifiers of [45 CFR 164.514(b)(2)(i)](https://www.ecfr.gov/current/title-45/subtitle-A/subchapter-C/part-164/subpart-E/section-164.514) (eCFR, up to date as of
  22 December 2026). All types, since the list ends with "any other unique identifying number, characteristic, or code". Of dates the year may stay, but for birth dates, whose year
  can tell an age over 89. The rule lets states and some three-digit ZIP codes stay; here the whole address is listed. Fingerprints, voices and photographs of faces are not recognised: pictures are listed as `unread`.
  The rule also asks that nobody knows of another way to tell who is meant (164.514(b)(2)(ii)); no program can say that.
- `court`: [Rule 5.2(a) of the Federal Rules of Civil Procedure](https://www.law.cornell.edu/rules/frcp/rule_5.2). Social Security and other taxpayer numbers, a `national_id`, cards, accounts and IBAN, and numbers of type `id`, which can be any of these; the last four digits stay;
  birth dates, of which the year stays; names of minors, of which the initials stay; and the lines at the foot of passports, which hold a birth date. The exemptions of 5.2(b) and what a court orders are not known to the program.
- `all`: all types, and nothing stays.

**`--json`** gives one object, `{"profile", "sha256", "values", "findings", "unread", "look", "look_few", "columns", "less_sure"}`, with `--strict` also `kept`, and with given texts, where there are such, `not_found` (their numbers), `not_found_names` (of lines with several names those that are nowhere, though others are there: `text` and `name`), `further` (`text` and `page` of each name that has a further first name which was not given) and `doubts` (`text`, `page` and `kind`: `middle`, `initial`, `surname`, `near`, `ending`, `title`, `halves`, `alone`, `part`, `second` or `date`, as [redact](#redact) explains them); with several files one line for each, with `file`.
`sha256` is that of the file. `"scanned":true` is there only when damage was found on the way and the file was read once more by scanning it, so that all finds are of one state of it; `redact --from` then reads the same state. Where more than one thing is wrong, `errors` has all of them and `error` the first. With `--jsonl` the record of no page has `sha256`, `profile`, `less_sure` and `errors`.
No limit ends the search in silence: where a page has more than 400,000 letters or 500 pieces in a row, or a file more than 400,000 names or values, one sentence says so with the page, and the status is 6, in `pii` and in `redact`. A table of five thousand patients on one page is far below that. A file can also put letters immensely far outside its page, by matrices that multiply each other: where their places are beyond what numbers tell apart, from some 10¹⁴ points on, `redact` says so with the page and the status 6.
In a file of 20 pages and more without a sure number of a person, a page is searched for guesses only when it is about persons by itself; a note says so, and `--sure low` and `--strict` search all.

A find has:

| Field | |
|---|---|
| `id` | its number in the list, from 1 |
| `type` | one of the names above, or `text` for what was given |
| `value` | half hidden, or whole with `--show` |
| `sure` | `high`: a check digit or a rare form with words that say the same, a clear label, or what was given; `medium`: right more often than not; `low`: a guess |
| `why` | what speaks for it, in words of pdfblood: `right check digit, after "routing no"` |
| `in`, `page` | `page`, `field`, `note`, `bookmark`, `metadata`, `attachment`, `tags`, `link`, `script` or `other`; the page is `null` for what is on none |
| `boxes`, `remove` | on a page: all of the value, and what the profile wants gone, a box (`x0, top, x1, bottom`) for each line; what lies in it for more than half belongs to it |
| `object`, `path`, `remove` | elsewhere: the object, the keys down to the text (none for the data of a stream), and which of its characters have to go, from and to. `/Contents/ActualText/2` of a page is the third string in its marked content |
| `keeps` | what the profile lets stand, such as the last four digits |
| `same_as` | the find whose name this repeats |
| `repeats` | nothing at this place speaks for it but that the same was found elsewhere |
| `incomplete` | a name beside a word that may be a part of it, which nothing decides; `redact` names the page. Of a given text it is one part, such as the surname behind its label or the half before the end of a page |
| `unseen` | nobody sees it on the page |

An entry of `look` has the `page`, how many `numbers` and `words` it is about, and their `boxes`, 2,000 at most; `look_few` has the pages with one to three such places. An entry of `columns` has the `head` of a column of type `id`, empty where it has none, and how many `values` it has.

The same value is listed once for each place, so a form field is there twice: as text of the field and on the page. `--jsonl` prints one record per page, with `findings`,
`unread` and `look` in `result`, and one with `"page": null` for the rest of the file. The exit status does not depend on whether something was found.

**How well it works.** Counted on 221 made documents of 55 kinds (claim forms, rolls, statements, court and travel papers) with 20,170 invented values. They were drawn with other programs than ours from public forms, and nobody
who wrote the rules has seen them; only their totals were looked at while the rules were made.

| | whole and under their type | found at all, also as `id` or another type |
|---|---|---|
| SSN, EIN, cards, IBAN, NPI, DEA, passport lines, Medicare, immigration numbers, IP and MAC addresses | 100 % | 100 % |
| routing numbers, record numbers, accounts, telephones, plates | 98 to 99 % | 98 to 100 % |
| birth dates, dates, licences, names, addresses, devices, VIN, e-mail | 90 to 97 % | 93 to 100 % |
| visa numbers | 83 % | 92 % |
| ages over 89 | 75 % | 75 % |
| passport numbers | 65 % | 87 % |
| minors | 62 % | 95 %, with a word more or as a name |
| numbers of health plans | 51 % | 93 % |
| driver's licences | 20 % | 97 %, most of them under another type |
| all | 92 % | 97 % |

Of 100 values fewer than one is given in part. That is on kinds of papers for which the rules were made.

**On papers of other kinds it finds less.** On 20 papers made last, each of a kind that was not used before (3,291 values), 72 % was found whole and under its type and 80 % at all, and in none of the 20 was everything found:

| | found at all |
|---|---|
| visas, immigration and Medicare numbers, VIN, plates, telephones, e-mail | 100 % |
| dates 95 %, passports 92 %, birth dates 85 %, driver's licences 85 % | 85 to 95 % |
| minors 78 %, names 76 %, addresses 63 %, health plans 62 % | 62 to 78 % |
| Social Security numbers | 58 % |
| record numbers 31 %, accounts 26 %, NPI 5 % | 5 to 31 % |

That was counted before the rules learned from these 20 papers. They find most of it now, which says nothing about the next kind of paper. What changed for all papers is that a value on a page about people is seldom left without a word: it is at least a guess, and the page is named.

So on a paper of a kind that you have not tried, expect misses, also of Social Security numbers, and have a person read it. Not every find of type `id` is a licence, a plan or a passport: numbers of
employees and customers get it too. The lines of type `look` help: of 139 made papers with a miss 138 had one. They also stand on most papers about people without a miss (238 of 260),
and on 321 of 4,756 public pages. Those without a line missed a name that no list knows, a part of an address or a date. In 4,756 pages of public documents no number with
a check digit was false but one that passes by chance; about one in eight of the different names listed there is no person (a guess from 75 of them, by eye). `tools/pii_make.py` makes documents and counts.

## redact

```sh
pdfblood redact chart.pdf --text-file names.txt -o clean.pdf           # one name or other text on each line; - is standard input
pdfblood redact filing.pdf --profile court -o clean.pdf                # what pdfblood pii finds, as far as Rule 5.2 wants it gone
pdfblood redact chart.pdf --types ssn,phone --mark label -o clean.pdf  # marks read [SSN] and [PHONE]
pdfblood redact scan.pdf --area 1:72,90,300,110 -o clean.pdf           # all in a box, pixels of pictures too
pdfblood redact chart.pdf --profile hipaa --dry-run                    # how many marks, on which pages; nothing is written
```

Writes a new file without what is named. The text itself goes, not only its look: the letters leave the content of the page, and the same text goes from everywhere else in
the file. The new file is then read again and searched. If anything of what was to go is still there, nothing is written and the status is 4. The original is
never changed. Everything happens on this computer: no network, no log, and no temporary file but the finished output on its way to its name.

**A person has to look at the result.** pdfblood removes what it is told and what it finds. It cannot know what else tells who is meant, and it does not read pictures. With `--profile` or `--types` it names the pages on which numbers, names or
dates that no rule knows stay, or went as guesses, and those with a scan or a picture: look at these first, and then at the others.

**In short**

- For papers that leave the house use a list of what has to go, or `--strict`, and look at the result. In our test with 40 made-up papers in English, 2,634 values, `--profile hipaa` left 13.6 of 100 values in the file:
  6.5 in papers with headings and sentences, 22.4 in papers full of codes. `--profile hipaa --strict` left 0.49 of 100, about 1 in 200, and 87 % of the harmless words stood.
- Status 0: nothing of the list was found in the new file. Status 6: a file was written, and a person has to look; the message says at what, and on which page. What can be somebody of the list in a text that no page shows, such as the replacement text for some letters, a mask, a pattern or a hidden note, is told with the status 6 as well; print such a paper to a new PDF, and redact that one. When a file is refused, nothing is written.
- `pii` and `redact` name pages for a person to look at. In that test they were 27 of the 39 on which something had been missed: a page that is not named can still hold something.
- What stays: words in pictures and in scans without recognised text, and letters drawn as shapes. Recognise the text first, or take the place out with `--area`.
- What stays: first names alone, nicknames and slips of the pen. Single words of a removed name that still stand are counted in a warning; a surname alone ends with status 6.
- What stays: text under something opaque, unless you give `--under-boxes`. A warning names the places.
- What goes beside the list: other forms of a name (`Vexmoor, Quillon`, `Q. Vexmoor`), mail addresses that hold it, and a longer first name (`Francisco Javier Gil` for `Francisco Gil`), which a warning tells, since it can be somebody else.
- The rest of a line closes up behind the mark, so that the gap does not tell how long the text was. `--keep-places` moves nothing, and the mark then shows the width.
- The information about the document and the tags for accessibility are always left out.

Known faults of 0.8.2: status 6 comes often, also for lists of ordinary terms, whose words are read as
names, and a short number can lead to a refusal when the file has the same figures as a measure. In some files a blank between two words of a line that was set anew is lost to the eye. On a slanted line that is drawn letter by letter and without blanks,
a name can stay with status 0: at about 6 to 28 degrees all of it, and the message then says that it was found nowhere in the file; on a steeper line its first letters, and nothing is said.

To choose by hand, let `pii` make a list, take lines out of it, and give it back. The list has places, not values:

```sh
pdfblood pii chart.pdf --profile hipaa --json > finds.json
pdfblood redact chart.pdf --from finds.json -o clean.pdf
```

**Options**

| | |
|---|---|
| `--text-file FILE` | texts to remove, one on each line, in UTF-8 or UTF-16. Lists with the surname first are understood, see below |
| `--no-heading` | the first two lines of that file are texts as all others are. Without it a line such as `Name` or `Last Name, First Name` is taken for the heading, is not looked for, and a warning says so |
| `--text WORDS` | one text; can be given again. It stays in the history of the shell and other users of the computer can see it while the command runs: a file or `-` does neither |
| `--profile NAME`, `--types LIST`, `--sure LEVEL` | personal data as [pii](#pii) finds it, from `medium` on, with `hipaa` also [guesses](#guesses) on pages about people; what is less sure is counted and stays. For papers of the United States in English; [other pages](#beyond) end with status 6 |
| `--strict` | all guesses and what [nothing explains](#strict), the same list as `pii --strict` |
| `--from FINDS.json` | the finds of `pii --json`, or what you left of them. A list of another file is refused. What has the type `text` goes wherever it stands, as with `--text-file`: a place alone is for `--area` |
| `--everywhere` | also the places where a value that was found may mean something else, and longer words that hold a given text, see below |
| `--area PAGE:X0,TOP,X1,BOTTOM` | a box in points from the upper left corner of the page before cropping, in the coordinates of `words`; `2-5:0,0,612,60` for several pages |
| `--under-boxes` | all that lies under something opaque that was drawn over it: for files that were blacked out by drawing, see below |
| `--mark black`, `label` or a word | black (default), the kind such as `[SSN]`, or your word in all of them |
| `--keep-last N` | 1 to 4 figures or letters at the end of each text stay |
| `--keep-places` | nothing else on the page moves; see below |
| `--draft FILE` | where the new file goes when a person has to look at it first, with the status 6. Then nothing is made at `-o`, and an older file there stays. `-` is standard output, with the report of `--json` on standard error. Another place than `-o` and the source; `--force` holds for both. In `--json`, `output` is then this file, beside `"draft":true` |
| `--dry-run` | says what would go, and writes nothing |

<a id="writings"></a>**What is found in which writing.** Whatever is told ends with the status 6, and the message names the page and the line of the list.

| a line of the list | goes | stays and is told | stays without a word |
|---|---|---|---|
| `Jane Roe` | `JANE ROE`, `Roe, Jane`, `Jane A. Roe`, `Jane Roe's` | `J. Roe`, `Ms. Roe`, `Roe`, `the Roes` | `Ann Roe`, `Monroe`, `Jane` |
| `Jane Ann Roe` | `Jane Roe`, `Jane A. Roe` | `Jane B. Roe`, `Roe, J.` | `Monroe` |
| `Anna Smith-Jones` | `Anna Smith`, `Smith Jones, Anna` | `Ms. Smith`, `Anna Smith-Brown` | `Anna` |
| `03/14/1961` | `3/14/61`, `14.03.1961`, `1961-03-14`, `March 14, 1961`, `03141961-001` | `19610314`, `503.14.1961` | `03/15/1961`, `March 1961` |
| `03/04/1961` | `3/4/61` | `March 4, 1961`, `04/03/1961` | `03/05/1961` |
| `(910) 555-0134` | `910.555.0134`, `9105550134`, `+1 910 555 0134`, `1910-555-0134` | `5910 555 0134` | `555-0134` |
| `+44 20 7946 0018` | `020 7946 0018`, `(020) 7946 0018`, `0044 20 7946 0018` | `5207 946 0018` | `7946 0018` |
| `219-09-9999` | `219 09 9999`, `219099999` | `5219 09 9999` | `219-09-9998`, `9999` |
| `044172209` | `44172209`, `4417 2209`, `0044172209` | `94417 2209` | `44172208` |
| `1,250.00` | `$1,250`, `1250.00`, `1.250,00` | `1,250`, `1250`, `1.250` | `1,250.50`, `11,250.00` |
| `Case No. 24-cv-01234` | `24-cv-01234`, `2024-cv-1234`, `1:24-cv-01234` | | `24-cr-01234`, `24-cv-012345` |
| `MRN 44-17-22` | `441722`, `44 17 22` | `9441 722` | `$441,722` |
| `12 Quay Street, Apt. 4` | `12 Quay St., Apartment 4` | `12 Quay Street` | `14 Harbor Street` |
| `jane@example.org` | `jane(at)example.org`, `jane [at] example [dot] org` | | `jane.roe@example.org`, `example.org` |
| `Disaster Relief` | `disaster relief` | `Disaster and Relief` | `relief` |

With `J. Roe` or `Ms. Roe` it matters whether the paper has the whole name too: then they go. Everything about names is [further below](#names), and the rest here.

**What counts as the same text.** Case, accents, blanks and signs do not matter: `123-45-6789` also is `123 45 6789`, and `José Núñez` is `JOSE NUNEZ`. A text is found over the end of a line, a column or
a page, also with footnotes, heads and feet, a figure, a table, a note in a box or an empty page between its halves, and a name also with an initial or one or two middle names there, over fields and notes, letter by letter, on slanted lines, and hidden under other things. A name is found with the surname first too (`Roe, Jane`), and with more or fewer middle names than were given, see below. Words count only
whole: `Roe` does not touch `Monroe`, nor `the Roes`; such longer words are counted and told with their pages, and `--everywhere` takes them. `12` is not a part of `12.5` or `12,000`, but a letter or another sign beside it makes no other number of it: it goes from `12A` and `0.33` from `0.33µF`. **A number goes only whole**: `18.00` takes nothing of `257.00` or `1,018.00`, and the labels `1`, `2` and `5` of a drawing are no `12,5`; but `1,250.00` is also `1250.00` and `1.250,00`, and `555-0142` is also `555 0142`. In scripts that put no blanks between words, such as Chinese, Japanese, Korean and Thai, a text goes wherever its letters stand.
Letters that look like others, such as a Cyrillic `а`, count as those, and ideographs in their old, new and simplified forms are one (`高橋` and `髙橋`). In addresses of mail and pages, in names of files and in the lines for machines of a passport (`P<USAROE<<JANE<ANN`) a name is found as `jroe`, `jane.a.roe`, `Roe_J` and `janeroe` too. What only a reader puts together counts as well: the full name of a form field (`Jane.Roe`), the label of a page from its prefix and number, a choice with what is shown for it. What marks in the file say of the letters (`ActualText`, also in pieces) is read as well as the letters. A number of six figures or more that is no amount goes also from inside a longer one. **A surname or a first name alone is not found by `--text`**: `Roe said` needs
`Roe` as a text of its own. A surname that still stands alone, also as `the Roes`, `ROE:` or `THE ROES`, is told with the pages and the status 6. It goes behind a title (`Dear Ms. Roe`) when the paper has the whole name as well. That is so for surnames that are words too, such as Price or Miller, at the head of a sentence as well. Four kinds of things are taken for something else, and only a warning with the number of the line tells of them, with the status 0: a surname beside another word with a capital that is no word of the language, and so can only be the first name of somebody else, as in `Ann Roe` or `we met Brisa Roe`, but not in `In June Roe paid` or `Will Roe pay?`, and at the head of a sentence, a line or a cell, where every word has a capital, only when a list of first names has it; one with another initial, as in `they met B. Roe`, but not where the letter can be the number of a paragraph, at the beginning of a line, or is the `V.` of `LEE V. ROE`; one that is also a word and is written small (`the miller`); the label of a figure, an amount or a date (`Price: 12.50`); and what is counted (`Page 3`). Behind a title, a greeting or a word for who somebody is (`Mr.`, `Dear`, `patient`, `witness`, `inquilina`) it is a name all the same, also in small letters, and so it is before a number of six figures or more, a Social Security number, a telephone or the day of a birth (`Miller 3/14/61`), in a row of cells (`Miller | 44`), and in capitals before what somebody says (`MILLER: I agree`). A name with a hyphen is read as it is and also with a blank there: with `Anna Smith-Jones` on the list `Anna Smith` goes, and `Ms. Smith` and `Ms. Jones` are told. A half that another word is joined to is somebody else's and never goes: `Anna Smith-Brown` and `Smith Brown, Anna` stay and are told. Other single words of a removed text are told in a warning, with the pages, or with the bookmarks, notes and fields, and with the numbers of the lines that have them.

**Letters drawn more than once.** Programs draw a halo, a shadow or a bold face with copies of each letter, of each word or of the whole line, up to nearly a letter away. They are read once, on level and slanted lines and along curves, and with a letter that goes all its copies go. Figures that are double, such as `11223344`, are no copies. Two copies far to the left and to the right of an empty middle, in a word beside others without a halo, can be read as double letters.

**Other writings.** Signs and blanks between figures and words make no difference, and some lines are found in other writings as well. A line that is an amount goes by its value: with `1,250.00` go `$1,250`, `USD 1,250`, `1250 €`, `1.250,00` and `1 250,00`, with or without cents that are `00`; `1,250` without a currency goes where it stands by itself, in a cell, on a line or between signs (`total: 1,250, paid`), and beside another word (`1,250 people`, `Page 1,250`) it stays and is told with the status 6; `1250` by itself, which can be a year or a house, and `1.250`, which can be one and a quarter, stay and are told with the status 6, and a number under 100 without cents or currency, such as `50` for `$50.00`, stays without a word. In an address, a line with a number and a word for a street, the usual short words count as the whole ones, both ways: `12 Quay Street, Apt. 4` finds `12 Quay St., Apartment 4`, and so for `Ave.`, `Rd.`, `Blvd.`, `Dr.`, `Ln.`, `Ste.`, `N.`, `Str.`, `C/`, `Avda.` and `P.O. Box`. A number of six figures or more behind a label (`MRN 44-17-22`) is looked for by itself, but never as an amount (`$441,722`), and so is one with letters behind a word for a case, a file, a claim, a policy, an account or an invoice in English or Spanish (`Case No. 24-cv-01234`, `Póliza n.º VX-0044172`), one of five or more with and without zeros in front, and the number of a case with both forms of the year (`24-cv-01234`, `2024-cv-1234`). Without its zeros a number of five or six figures can be a postal code or a page of others: `44172` goes for `Policy VX 0044172` only behind one of these words, as in `VX 44172`; elsewhere, and everywhere for `0044172`, which has none, it stays and is told with the status 6. A telephone with an extension or a word behind it (`+1 (910) 555-0134 ext 12`, `910-555-0134 (home)`) is looked for by itself too, and the extension goes with it. A mail address is found with `(at)` and `[dot]`, and a link with and without `https://` and `www.` Everything else needs a line of its own: an amount beside other words on its line, amounts in words or in thousands (`$1.25 million`), an address without its number or town, `First Street` for `1st Street`, a shortened number such as `ending in 4417`, a name in another alphabet or spelling (`Mohammed`, `Muhammad`), and a short name (`Bob` for `Robert`). Initials with points and a word beside a number are a name (`S.P.K. Stone 441`), but not with an abbreviation or a word that counts something: `P.O. Box 4417`, `U.S. Route 12` and `C. Item 441` take nothing from others, and what can be both, such as `C. Page 4` and `S. Prado 441`, is told. For days and telephones see below.
Signs around a text go with it when they belong to nothing else: the brackets of `(555) 010-0199`, a `#` before a number.

**Terms.** Every line of a list is looked for as a name, in all its forms. A line can be a term all the same, such as `Disaster Relief`; then nothing is said of one of its words by itself. That both of its words stand near each other is always told. It counts as a term when its words are ordinary words of English and in no census, or when the paper, which writes names with capitals, has all of them in small letters too. In doubt it is a name: under a heading for names, beside a second person or lines that are names, with a title or a comma, where the paper has it behind a title or a label, in cells or with an initial. It is one also where one of its words stands a single time with a capital between small words, as in `the bank wrote to Baker` or `we asked the Bakers`, or is set off as a name is (`Signed: Sailors`, `Sailors (tenant)`, `SAILORS V. BOSTON`), or has a capital anywhere and a census has it as a surname or the paper never has it in small letters.

**Days and telephones.** A line that is a date, or has one beside a name or behind a label such as `DOB`, finds that day in all writings: `03/14/1961`, `3/14/61`, `14.03.1961`, `1961-03-14`, `March 14, 1961`, `14 de marzo de 1961`, `the 14th day of March, 1961`, with the names of the months in English and Spanish. Where the day and the month can be exchanged, as in `03/04/1961`, only the same order of the numbers goes, and `March 4, 1961` and `04/03/1961` stay and are told with the status 6; so are eight figures without a sign, `19610314`. The other way round, `March 4, 1961` finds every writing with a name of the month and `1961-03-04`, and tells `03/04/1961`. Told and not taken are also figures with two for the year behind a word that is none for a date (`Section 14.3.61`, `P/N 03-14-61`), and with two figures for the year in the list a day that has four in the paper, as `3/14/61` and `March 14, 1961`, unless its page calls it a birth; and the other way round `3/14/26` for `03/14/1926`, which can be of this century. What stands in the paper just as the list writes it goes whatever stands beside it, as in `07/20/2016-07/21/2016` or `Room 12 March 14, 1961`, and also with letters joined to it; a figure joined to it can make another day of it, `1/02/1961` in `11/02/1961`, which stays; the figures of a day in the order of the list with one sign between them or none go also where they are a part of a longer number, `03141961-001` or `19610314-1234`, and with a figure joined to them they stay and are told with the status 6; should a text of the list ever still stand so in the new file, that is told with its page and the status 6. A day is read whole: the year of the day before belongs to that day, `15-16 June 2020` loses its second day when that is on the list and is told for its first one, and the numbers of sections (`§ 4-15-10`, `4-15-13. Repealed.`) and a row of months (`Sep 20 Oct 20`) are told and stay. A day that the end of a line cuts within a number goes where its parts lie over each other in one cell, or end one line of a paragraph and begin the next, and no part is a day by itself: `11/2` over `7/1968`. `11/27/19` over `68` can be a day and the number of a page or of the next row: it stays and is told with its place and the status 6, and so are two numbers over each other that make one of fewer than nine figures, and two cells of a row, `11/27/19 | 68`. A telephone goes with the code of its country, with the figure that is dialled at home (`020`, `8 912`) and with neither, whichever of these the list has, for the codes of some ninety countries and for any other that the list has behind a `+` and a sign. A list with telephones in one piece is read so as well: `919820012345` is `098200 12345`. Whose country a number without a code is of nobody knows, so `8912 345-67-89` is told and not taken when the list has `9123456789`. A code counts only where it is a word of its own: the `1` of `Room 1  (555) 010-0142` or `45.01` stays. No figure of another number or another line is cut, but what stands as the list writes it goes also where a figure touches it, as in a record without blanks, `219-09-999903/14/1961`, and that figure stays. A long number that is written in another way than in the list and has a figure joined to it, `5219 09 9999`, stays and is told with the status 6; so is what stays of a telephone whose last nine figures are those of a line of the list. The end of a telephone alone, `555-0134` for `415-555-0134`, stays, and a warning tells of it.

<a id="names"></a>**Lists of names.** Lists come from other programs, and papers write names in their own ways. Of `ROE, JANE M`, `Roe<tab>Jane<tab>M`, `"Roe, Jane M." <jane@example.org>`, `Dr. Jane M. Roe, MD`, `Jane "Jay" Roe`, `Name: Jane Roe` or `Jane Roe (DOB 03/14/1961)` the program
takes the first name, the surname and the middle names, and looks for them in every order. Columns can be parted by commas, semicolons, tabs, pipes or blanks, and a first line such as `Last Name, First Name, MI` says what they hold. Titles, degrees, endings such as `Jr.`, counters and what somebody is (`- plaintiff`) are left off, two people on a
line are two, also with a comma alone between them where everybody knows both first names and neither surname is a first name too (`Karen Roe, Mary Doe`, but not `Prado Ruiz, Ana María`; `Karen Roe, Mary Lee` is told with the status 6; where nobody knows the first names, the surnames alone are told), and a number of six figures or more beside a name, or an address, is looked for by itself. Notes say how many lines were read so, and which have other parts that were not looked for alone. When less than half of a list is found, that is said.

A line can also be pasted as it stands somewhere: `Jane Roe 219-09-9999`, `44172209 JANE ROE`, `Row 12 Jane Roe`, `To: Jane Roe <jane@example.org>`, `Jane Roe, CEO`, `Estate of Jane Roe`, a row of HTML. Whatever signs it has, two to four words in it that read as a name are looked for as one, and so is every number of six figures or more, day, telephone and mail address beside them; the line as a whole is looked for too, and a note says which lines were read so. A small number beside a name, such as an age or a room, is not looked for by itself. An address, a firm and words of the language are never read as a name in this way. What is not certain is told with the status 6 and stays: the second person in `Jane Roe, wife of Otto Lee`, or a name whose words are all words of the language. 

**Headings, and a net under the list.** A first line such as `Name`, `Last, First` or `| Name | MRN |` says what the columns hold, and a message says how the list was read (`name, number`). A line that does not fit its heading, or has a comma in a column of names, is read as if there were none too, and what both readings find is looked for. However a line was read, its words are looked for once more in the finished file: when two of its words still stand near each other in one line, or its number of six figures or more does, that is told with the line and the pages, and the status is 6. One word alone is not enough, nor are words that all belong to the language. An address of mail is one text for it: only all of it in a row counts, and not its words in `www.example.org`. When most lines under a heading were found nowhere though their words stand in the file, it is said that the list may have been read wrongly.

| the list has | the paper has | |
|---|---|---|
| `Roe, Jane M` | `Jane Roe`, `Jane M. Roe`, `Jane Mary Roe`, `Roe, Jane` | goes |
| `Jane Roe` | `Jane M. Roe`, `Roe, Jane Mary`, `Jane (Jay) Roe` | goes. How many names had a further first name written out, as `Jane Mary Roe`, is told in a warning: it can be somebody else |
| either | `Jane Roe` and `J` in the next cell | the name goes and the letter stays: it can be a sex, a shift or a mark |
| either | `Last name: Roe  First name: Jane`, on one line, on two, in cells beside or below each other, or in two fields of a form that are called so, also with other fields between them | both go |
| `Roe, Jane M` | `Jane X. Roe`, `Roe, Jane Xenia` | stays, and is told: status 6 |
| either | `J. Roe`, `J. M. Roe`, `Roe, J`, and the whole name somewhere in the same paper | goes |
| either | `J. Roe` or `Roe, J` alone, with the whole name nowhere in the paper | stays, and is told: status 6 |
| `Jana Vexnerová` | `Jany Vexnerové`, as Polish, Czech, Russian, Greek, Hungarian, Finnish and other languages say it in a sentence | stays, and is told: status 6 |
| `Jane Roe` | `Jane Roe's file`, `die Akte Jane Roes` | goes |
| `Jane Roe` and `Adam Roe` | `Jane and Adam Roe`, `ROE, JANE & ADAM`, `Jane/Adam Roe` | all goes. With one of them on the list that one goes, where the other name is clearly a first name; else it is told: status 6 |
| `José María Vexal de la Roca` | `VEXAL DE LA ROCA, J. M.`, `José María Vexal`, `J. Mª Vexal` | goes |
| `María Ángeles Vexal`, `Francisco Vexal` | `Mª de los Ángeles Vexal`, `D.ª M.ª Ángeles Vexal`, `Fco. Vexal`, `Fca.` for Francisca; and the other way round | goes |
| `Jürgen Vexmühle` | `Juergen Vexmuehle`, `J. Vexmuehle`; and the other way round | goes, with `ae`, `oe`, `ue` and `aa` |
| `Jane Roe` | `Jane Roe-Lee`, `Jane Roe/Lee` | goes with the second surname |
| `Jane Roe` | `Jane Roe (Lee)`, `Jane Roe y Lee`, `Jane Roe née Lee` | the name goes, the second surname stays and is told: status 6 |
| `Jane Roe` | `Mr. Roe`, `Dr. Roe`, `Sra. Roe`, `Herr Roe`, and the whole name somewhere in the same paper | goes |
| `Jane Roe` | `Roe` alone, `the Roes` | stays, and is told: status 6 |
| an IBAN | the account number in it, without country and check digits | goes |
| either | `Jane and Roe`, both words within three words of each other in any other way, or one that stays so near another that goes | stays, and is told: status 6 |
| `Jane Roe` | `Adam Roe, Jane Lee` | two other people: stays, and is told: status 6 |
| either | `jane.roe@example.org`, `Roe_Jane.pdf` | goes, but does not count as the name itself: when that is all that was found, a warning says so |

A letter and a surname alone can be somebody else, so they are for a person to judge: give `J. Roe` as a text where it is the same one. Where the paper has the whole name as well, it is taken for the same person, also when two people of the list share the letter and the surname. Names that `--profile` or `--types` find are looked for in the same ways, and so are those of `--from`.

Names are looked for in these forms in languages with Latin letters, and with their labels in English, Spanish, French, German, Portuguese, Italian, Dutch, Polish, Czech, Turkish, Hungarian, Vietnamese and the Nordic languages; in Russian, Ukrainian, Greek, Arabic and Hebrew as far as words of a form and initials go. In all other languages the name as it was given is found,
and of its parts only what a person has to look at is told, with the status 6: in Chinese, Japanese and Korean the surname and the first name near each other (`姓：山田　名：飛楠`), one of them with a title or a role (`山田さん`, `被告王`), or a surname or first name of two signs and more by itself, in Arabic and Hebrew a name behind a small word that is written with it (`لشرة`). Put such a form on the list as well where it has to go.

**What was personal once is personal everywhere.** With `--profile` and `--types`, a value that was found in one place, such as a number behind its label, goes from every other place too, where nothing says what it is.
How many places that were is said. Some values can be innocent elsewhere: a birth date that is also the date of a letter, or a surname that is also a word. These stay, and standard error says how many there are, on which pages, and that
`--everywhere` takes them too.

**What lies under a box.** A black box over a name hides it from the eye and from nothing else. With `--under-boxes` everything goes that lies under something opaque: boxes of any colour and size, other shapes, thick strokes, pictures,
signs that are blocks (■ █), what hides only together, such as strips side by side, a hatch or a scribble, what is painted through a mask that is all white there, stamps, annotations such as the black square of a viewer, and the places of redactions that were proposed and never carried out. The cover stays as it was drawn, and so does what stands on it. What went is said with page and place, and `covers` in `--json`
lists it; `--dry-run` shows it before anything is written, since a white box can also be the ground of a new line, and a picture can lie over text that belongs to it. Without the option nothing of this goes, and a warning says where such covers are.
Of what a cover hides in part, letters go of which it hides half or more (seven tenths where several things do it together), pixels go under its outline, and other drawings stay whole until next to nothing of them is seen; a warning names the pages, and the status is 6. One thing that is half clear, or what lies on a layer that is off, or is a hidden
annotation covers nothing, and what is mixed with the colours under it covers only when it is black. Of other masks, of paint that is seen through letters, and of other mixtures the program cannot tell whether they hide something: when one lies over text or pictures, a warning names the page, and with the option the status is 6. Where drawings alone lie under a cover there is no warning without the option: most charts are made so.


**Letters in the colour of their ground.** Whoever chooses black as the colour behind a name in a word processor gets a black bar, and the letters lie on it, not under it. With `--under-boxes` such letters go as well: black on black, white on a white box, a name that was painted once more on top of its box, a field over a black
bar, and letters under so many half clear layers that nothing is left to see. Colours count as one when their contrast is below 1.25 to 1 (1.08 for letters larger than 24 points), or when both are nearly black. A yellow or light grey marker under black letters hides nothing, and nothing goes. White letters on the bare paper are told with their
place and stay, with the status 6: `--area` takes them. Without the option a warning names all these places, whatever else was asked for.

Parts of pictures that no page shows go always: what a frame cuts off, what a mask makes transparent, rows below the height that the file gives, and whatever stands behind the end of the picture in its data.

**What goes besides**

- *On the page*: the letters, also where they are invisible, clipped, outside the page or on a layer that is off, in forms, patterns, masks and fonts made of drawings; underlines and shades as wide as the text; blanks at the ends of its line; dots that lead from it to a number;
  `ActualText`; links, highlights and notes that lie over it. Pixels under an area or under a removed text on a scan go from the data of the picture and its mask; the others stay as they were, in a JPEG too.
- *In forms*: the text in values, defaults, choices, captions and names. When a number is spread over several fields, each of them loses its part. Of a choice that changed the other choices go too. A box that takes a letter of a field takes its value, its default, its rich text and its whole drawing, wherever the field is shown, as a value can be longer than what is seen of it. In a field of several lines the words that are still seen stay, where value and drawing say the same letter by letter. A box on the frame that takes no letter leaves the field, with the status 6 where it has more than is seen. Two fields of one full name count as one, and so does a value in the field above and in the places that show it. A field with letters beyond its edge, or with a default value that says other words than its value, is named without any box too. An empty field with a default value keeps that under a box, and is named. One over a menu or a list takes all its lines, also when none is chosen, one over a tick the tick, and one over a button its caption.
- *Always, as it could hold anything*: title, author and other metadata, attachments, scripts, XFA, private data of programs, tags for accessibility, signatures, thumbnails, boxes that only propose a redaction, links to other files, older versions of the file, and objects that nothing
  uses. All that was there is named on standard error. Encryption goes as well.
- *In bookmarks, page labels and names of layers*: only the text; the rest of them stays.

**What the rest could tell.** The place of the next word says how wide a removed name was, often enough to pick it out of a list ([Bland, Iyer and Levchenko, 2022](https://arxiv.org/abs/2206.02285)). So a line where something goes is set anew: marks have one of three
widths, by the room there is and not by the text, or that of their label, and what follows moves up to them. What is set to the right or in the middle stays so, and in a table each cell is set by itself: what stands in the others does not move.
Underlines, shades and a frame around that line alone are drawn anew with it. All other drawings keep their place, such as the marks of a chart, and so does a frame or a clip in which other things stand as well.
Fonts keep only the letters that are still in use, under new numbers. Their names are written anew from a list of known typefaces, and one that is not in it becomes `Font`: a name can stand there too.
What a font says of the height of its letters is that of the whole font.

`tools/redact_attacks.py` tries what is known to bring a text back: to take a mark away, to read under it, in older versions of the file, in thumbnails, in rows of a picture that are not shown, behind the end of its data, and to measure the gap.
For the last it sets a line in 52 ways, each with 40 names, numbers and dates. In 43 ways all of them give the same bytes, so nothing is told. In the other 9 the file
tells which one it was, and pdfblood says so: among them a rule or a short line behind the name, a name squeezed to fit a width, tables, and scans.

So a warning that a width stands in the file can be trusted, and that there is none is no proof that nothing does. Some things still tell something:

| what stays | what it tells |
|---|---|
| marks on scans and over letters drawn as shapes, and with `--keep-places` | they are as wide as the text was. That is enough to pick a name out of 300. pdfblood says so when it occurs |
| what stands beside, around or below a removed text and kept its place or its size because of it: a column or a frame as wide as what stood in it, a rule that ends with the line, things beside a line that runs up the page, a text far behind it that no other line explains, a name that was scaled to fill a width, a line that begins where the text ended, a line of which nothing says how it is set or that ends at a margin by chance | the same. A warning names the place, as an `--area` that takes it out too. The width of a number says nothing, as all of its kind are as wide |
| a frame, a picture, a note or a field beside the text, which moves along with the line | at which half of a point it ends, which is one bit at most. Not said |
| where the lines of a paragraph break | roughly how long the text was. **It adds up**: in one test with 300 names a letter that has the name in one paragraph told 1.1 bits of 8.2, with 12 mentions 3.6 and with 40 mentions 5.6, and then one name in nine could be told from all others. Said in a note |
| how many marks there are, and what the words around them say | nobody can hide that |

**What it cannot do**

- Text in pictures and scans is not read. A text that was recognised in a scan goes with the pixels under it, but only where the recognition was right. Pages with pictures are named: a person has to look. When something was looked for and a page is a picture without any text, or a scan (four fifths of the page and more) whose
  text stands in less than a quarter of its rows, the status is 6.
- Text drawn as shapes, without letters, is not known as text. A page on which most letters are drawn so is named, and when something was looked for the status is 6. `--area` removes it. When a text that nobody sees stands over the shapes, as programs put it there, the shapes go with it.
- In a damaged file an object can be found at a wrong place only when something asks for it, and then the whole file is scanned and newer versions of other objects can come up. All of `redact` begins again then with the file as the scan has it, so that what is searched is what is written. A list of finds that was made of another state of the file is refused with the status 4. An `--area`, and the `--pages` of `pii`, name a place on the file as readers show it: where the scan leads to other pages than the table of the file, in number, order, size or turn, or to something else that is drawn on a page that was named, that is refused with 4 too, as nobody can say which of the two was meant. An object that the table has at a wrong place does not count as a difference.
- Halves of a word that stand near each other in no order in which a page goes on are told, with the status 6, and stay. So is a name whose first half ends a text and whose second half begins one, up to two pages further, with other running text between them, and a word or a number that is parted by the end of a page and goes on up to four pages further, behind a form, a turned table or figures. Whole words of a name that stand further apart than three words are told as single words, but for those behind the labels of one form.
- Two words of a name in different cells or lines of a drawing are told, with the status 6: the page says that they are no name, and the drawing by itself does not.
- Setting lines anew has a limit of work for each page, far above what real papers take: a list of some hundred pages with a frame around each cell uses a hundredth of it. A page made of tens of thousands of names that stand close to each other or to drawings can reach it: then nothing is written, with `limit_exceeded` and the status 4. `--keep-places` moves nothing and needs little of that work.
- A page with thousands of things that lie over each other is looked at up to a limit. With `--under-boxes` such a file is refused; without it a warning says that not everything was looked at.
- Small pictures that are written into the content of a page, and not beside it, keep what a frame cuts off from them. Under an area, a removed text or, with `--under-boxes`, a cover they lose their pixels like others.
- A font can draw other letters than all of its tables say, as some protections against copying do. No table of the file shows that, so such a text is not found.
- When a program writes two cells of a table as one string without a blank, as LaTeX does where they touch, the name in it is a part of a longer word: that is said, and `--everywhere` takes it.
- A piece of a text that a narrow cell, a column of a report, stars or dots cut off goes when it has six letters or figures or more and is not a part of one word alone, such as `536-22-81**`. Less than that is told, and stays. A whole number of others can begin like a longer one of the list, as `63481` for `6348123`: it goes only where a clip, the next cell or stars cut it off, where the rest stands below it, or where its groups say that it goes on, and is told with the status 6 elsewhere. The same holds for the number of an account that ends within a group: it goes with eight figures of it, and is told with less. A word counts as cut where a clip ends or the next cell lies over it; before a gap and at the end of a line it is cut when it is no name and no word by itself. So `Ana Martín` stays with `Ana Martínez` on the list: within a sentence without a word, and with the status 6 at the end of a line and where the next column begins behind it, however close and with whatever sign; `Martínez, Ana` before `Martínez, Anabel` likewise. A name that is in no list of names is told within a sentence too, as it can be somebody else or a rest. An address of mail that ends behind its `@` before the whole of it is there is told or goes.
- `Mueller` is not `Müller`, but for the lines of a passport (`MUELLER<<JOHANN`), and a letter O is no zero. Where such a spelling stands, that is told.
- In Chinese, Japanese and Korean a name of one or two signs also goes from inside a longer one. How often that was is said.
- Texts are not looked for in codes that a person has to undo: letters put in the place of others, base 64 beyond the usual, `&nbsp;` or `\u0041` printed on the page.
- In Khmer and Burmese the signs that hang on letters do not count, as files give them in different ways: a name with other vowels and the same letters goes as well.
- Initials, nicknames and descriptions of a removed person stay: `JR` in a circle beside the name, "the plaintiff's sister".
- Letters whose font does not say what they are cannot be compared. They are counted, their pages named, and the status is 6, whatever was asked for; for signs that never have a letter beside them, in a font without letters, as formulas, arrows and bullets have them, there is a warning only, but for several different ones far apart in one line, as the figures in the boxes of a form. Papers that were printed to PostScript and made into a PDF from that are often so on every page: what is left of a letter there is its outline and a number. Then a
  sentence of its own says that most letters of the page cannot be read. Such a paper has to be printed anew, or its text recognised, before it is redacted.
- A text under an `--area` goes from that place only. Name it with `--text-file` too when it stands elsewhere.
- The new file has no tags, so screen readers have less to go by.
- A text that is found nowhere is said in a warning, by its number in the list. The file is written all the same, and the status is 0, unless both words of a name stand near each other.
- When common words are removed, those that stay can come to stand beside each other and read like a removed text. Then the page is set anew without moving anything, and what still reads so goes as well. Where that does not help, as in a drawing beside the pages, nothing is written; the message says which text it is, by its number or its kind, and where it stands.
- Two people who are named together can lose more than they should: the surname at the end of one line and the first name on the next may be two. Two rows of a register are read as two people, but not always where each begins with two surnames: with `Rocío Blanco` in the list, `Cortés Peña, Alberto Rocío` above `Blanco Domínguez, Mercè Ainhoa` loses `Rocío` and `Blanco`, with the status 0. Where a list is long and its names are words, look at the marks.

**Before you send it**

- Give the surname a line of its own when letters say `Dear Ms. Roe`, and nicknames.
- Redact all copies with the same list. Two copies of one paper from which different things went show together what each of them hides.
- Redact last: rotate, merge, or drop pages first. Every part that is merged in later brings its own title, attachments and texts, a cover sheet too. After that only compress and encrypt. Do not make pictures small before (`--for screen`): in them a person sees less of what has to go.
- Call the new file something that does not say the name. A warning comes when it does.
- Read the errors and warnings, which stand first, and then look at each page.

**Exit status**: 0 when the file was written; 6 when it was written but something has to be looked at: letters that cannot be told, content that could not be read, a page that is only a picture, somebody who may be the person of a list, two halves of a word near each other, and with `--under-boxes` letters that are hidden in part or stand white on the paper; 4 when it was not written. A search that reaches a limit, of work, memory, depth or number, is never taken for a whole one: then nothing is written, or the status is 6. Standard error and `notes` in `--json` say why, errors before warnings and warnings before notes. A file is refused with the kind of text that still stands and its place, never with the text. `--json` gives
`output`, `bytes`, `pages`, `marks`, `marked_pages`, `types` (how many finds of each kind), `covers` (with `colour`: `ground` for letters in the colour of what lies under them, `paper` for those on the bare paper), `notes` and `look`. None has a value in it. When the PDF goes to standard output, `--json` gives this as one line on standard error.

**What to look at, as data.** `look` in `--json` has an entry for each page, or part of the file, that an error or a warning names, errors first. Every error and every warning on standard error has at least one, so with the status 6 it is never empty:

```json
{"why":"alone","kind":"error","code":"unsupported_feature","page":3,"in":"page","texts":[2],"words":[{"text":2,"from":5,"to":8}],"boxes":[[72,81.2,101.5,92.3]],"count":1,"text":"the surname of a name to remove still stands alone in 1 place, on page 3: ..."}
{"why":"alone","kind":"error","code":"unsupported_feature","page":null,"in":"bookmark","texts":[2],"words":[{"text":2,"from":5,"to":8}],"places":[4],"count":1,"text":"the surname of a name to remove still stands alone in 1 place, in bookmarks: ..."}
```

`kind` is `error` or `warning`, and `code` that of the error, null for a warning. `page` counts from 1 and is null outside the pages; `in` says where it is: `page`, `bookmark`, `note`, `field`, `other` (titles, attachments, metadata, labels of pages, and what no page shows: the text that is said for some letters, a mask, a pattern, a hidden note) or `file` for the whole of it. `texts` are the numbers of the lines in the order given, never the texts themselves. `boxes` are x0, top, x1, bottom in points, where the places are known, 200 at most, and `count` says how many places there are. Beside the pages there is an entry for each line of the list and each kind of place, and `count` is that of its places there. `words` says which words of the line still stand there, as characters of the line without the blanks at its ends: `from` is counted from 0, and `to` is the first one behind the word, so that no text of the file comes back; of a day or a number in another writing it is the one that the line has. `places` are the numbers of the bookmarks, the notes or the fields, from 1: bookmarks from the top down with those below each, notes over all pages without the boxes of fields, and fields in the order of `pdfblood form`. In Python a word is `line.strip()[from:to]`; JavaScript needs `[...line.trim()].slice(from, to)`. In the results of the libraries both count in the text as it was given: `text.slice(from, to)`. `names` stands beside the number of a line with several names, such as `Jane Roe; Ann Vexmoor`, when only some of them are meant: 2 is the second. A key that is not known is left out. `text` is the sentence, which is the same for all the pages it names. `why` is one of these:

| `why` | What a person has to look at |
|---|---|
| `alone` | the surname of a name stands by itself |
| `middle`, `initial`, `surname`, `near`, `ending`, `title`, `halves`, `part`, `second` | a name can be somebody of the list: another middle name, initials, another surname, both words near each other, an ending, a title, two halves, a part of a name, a second surname |
| `date` | a date can be a day of the list or another one, or figures can be something else |
| `still` | a text of the list still stands on the page |
| `cut_name` | a shorter name stands at the end of a line or before a gap, with which one of the list begins |
| `net` | two words of a line of the list, or its number, still stand near each other |
| `columns` | most lines under a heading were found nowhere though their words stand in the file |
| `guessed` | words beside a small number were read as a name and went |
| `line` | words of a line of the list that says more than a name can be one |
| `amount` | a number can be an amount of the list without its cents, or with a point that can part decimals |
| `form` | the same outside the pages |
| `further` | a name has a further first name that was not given |
| `spelling` | a name stands in another spelling |
| `words`, `longer_words` | a single word of a removed text; a longer word that holds one |
| `names_of_parts`, `drawing` | a name in the names of two parts of the file, or in two cells of a drawing |
| `missing`, `few_found` | a line of the list, or one name of a line with several, was found nowhere; less than half of the list was found |
| `heading`, `other_parts` | a line was taken for the heading of the list; a line has more than a name, and its other parts were not looked for |
| `beyond_rules` | a page that the rules for personal data do not reach, as one in another language |
| `no_finds`, `finds`, `search` | no personal data was found; the list of finds names nothing, is not complete, or is of an unknown file; the search for personal data came to a limit |
| `no_letter`, `no_cover` | a place of the finds has no letter; `--under-boxes` found nothing |
| `file`, `unlocked` | the file is damaged, or was encrypted; the new one has no password |
| `file_name` | the name of the new file says what was removed |
| `other` | what has no word of its own yet: the sentence says it |
| `cut`, `cut_amount` | a removed text stands cut off, or an amount or a number can go on; a part of a number is left that the end of a line cuts |
| `letters_unknown`, `signs_unknown` | letters or signs of which the file does not say what they are |
| `unread`, `limit` | content that could not be read; a search that reached its limit |
| `picture`, `picture_kept`, `picture_unseen` | a page that is only a picture; a picture that stayed whole; pictures from which hidden parts could not be taken |
| `shapes`, `thin_text` | letters drawn as shapes; text too thin to be read |
| `covered`, `covered_picture`, `partly_hidden`, `mixture` | text or pictures under something opaque, text hidden in part, or through a mask |
| `field_emptied`, `field_part` | an area or a cover took all that a field said; a field of several lines keeps the words that are still seen |
| `field_grazed`, `field_beyond` | an area touches a field without taking a letter, and the field has more than is seen; a field has letters beyond its edge or another default value. `boxes` are the fields, on every page on which they stand |
| `ground_colour`, `paper_colour`, `pattern` | text in the colour of its ground or of the paper, or painted with a pattern; a pattern with letters under an area that is drawn too often to be cut |
| `proposed` | redactions that were proposed and not carried out |
| `addresses` | a text was found in addresses or links |
| `width`, `repeated`, `same_page` | the width of a mark can tell the text; a place that is drawn again elsewhere; a page that is the same as one with an area |

**How it was tested.** In 2,056 redacted files nothing of what was removed could be read again, with nine readers (pdfblood, MuPDF, pypdf, pdfminer, pdfplumber, PDFium, Poppler, Ghostscript, and all objects, names and streams
unpacked with qpdf's library): 1,500 made documents from three programs with 55,446 invented values, and 556 runs over public test files, many of them odd or damaged, from which words and numbers were removed at random.
What the readers did report was looked at one by one: words that came to stand beside each other by chance, and names of the PDF format, and two words at the top of a list that were taken for its heading, which is said. Of 352 public files that were written anew with nothing to remove, 325 look the same to the
pixel in PDFium, 328 in MuPDF, and 348 give the same text; most of the others are damaged, held attachments or signatures, or use a font that is not in the file, for which a viewer takes another one now that its name is gone. Pictures with transparent
parts can differ by a shade at their edges, since the colour of what nobody sees is gone.
Of 1,500 files with a name put into an object at random, none kept it. A document of 352 pages takes 1.1 seconds, one of 309 pages full of Japanese 1.4. `tools/redact_test.py` holds the cases that were found on the way.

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

The metadata may claim PDF/A or PDF/UA, or say that the file is an electronic invoice. What is known to be false afterwards goes out of the metadata, with a note: PDF/UA when tags are left out, and then a PDF/A-3a
claims 3u; PDF/A-2 when files are added that it does not allow; the invoice when its XML is left out or a second invoice is added. What may be false, because a file without that claim or with another colour profile is added, stays, and a note says so.
Files inside that belong to the document stay so (`/AF`).

An electronic invoice has to be the first file of a `merge`, as the metadata is that of the first; a note says so when it is not.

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
complete. Whoever ends the working process by force in the very instant in which the new file gets its name may find it there whole, and then the message says so. `--json` gives `input`, `output`, `pages`, `bytes_before`, `bytes` and `notes`, `replaced` as below, and `output_mark`. A file that is encrypted already and needs a password has to be decrypted first:
`pdfblood decrypt a.pdf -o - | pdfblood encrypt - -o b.pdf --password-file new.txt`.

## tag

```sh
pdfblood tag report.pdf                                        # what is open: pictures without words, a missing title
pdfblood tag report.pdf -o tagged.pdf                          # puts the tags in; status 6 while something is open
pdfblood tag report.pdf -o tagged.pdf --title 'Report 2026' --lang en --alt 1='Sales by month, rising from 3 to 9 million' --alt 2=
pdfblood tag report.pdf --json > open.json                     # fill in an "answer" for each entry of "open", then
pdfblood tag report.pdf -o tagged.pdf --answers open.json
pdfblood tag report.pdf -o tagged.pdf --draft look.pdf         # to look.pdf while a person has to look at it first
```

**What it is not.** It puts in a structure, so that a screen reader finds headings, lists, tables and the order. It does not make a PDF accessible, and status 0 does not say so.

- **Listen to the result before you give it to somebody, and compare it with the original.** A file can be heard worse than before: tables that are drawn in pieces, tables of words without lines that the file draws by columns, blocks side by side, pages that `Print to PDF` made.
- Leave files whose maker wrote tags.
- Edge can join two words where the output names `borders`, and counts columns wrong where cells are empty.
- Signs that are drawn and not written, such as a cross in a box, are not read. They are listed with their places.
- Arabic, Hebrew and Persian are not ready. A file that is written from right to left by a twentieth or more is refused: with the letters in their order Edge reads Arabic right and Acrobat parts its words, with them as they were drawn it is
  the other way round, and nobody has listened to Hebrew. Where there is less of it, that is told.

**The libraries** for [Node.js](node.md#tags-for-screen-readers) and [Python](python.md#tags-for-screen-readers) have it as `tag`, in browsers and Workers too. They differ on purpose: the command writes the file with an open question or a doubt and gives 6, and they give no file then, but
a `NeedsReviewError`. **A file that only a checker refuses they give back**, where the command gives 6: it does not pass PDF/UA, and `checker` is `refused`.

Puts a structure into a PDF that has none, for screen readers and other programs: headings with their levels, paragraphs, lists, tables with their head cells, links,
figures, fields of forms, and the order in which all of it is read. The numbers of the pages, lines and grounds are marked as decoration, and a running head from the second time on. It finds
what [markdown](#markdown) finds. Marks are put between the operators of a page. An array of strings that holds text of several cells or paragraphs is ended between them, which draws the same. What one string holds stays together: a table of which each row is one string becomes a paragraph for each row, which is said with the page.
Cells are heads where they are bold over plain ones or words over figures; those of the first column where they are bold, or where nothing stands over them.

**All that is seen is read.** A line at the edge of a page is left out only when it is the number of the page, which goes up with the pages, or when at least two other pages have the same line at the same height, which is
then read once. A line that differs in any other figure is another line. Words with the number of the page beside them (`Annual report 12`) are read once when at least three other pages count on in the same way; that is told as a doubt. A date, an
amount, `Chapter 2` over the second chapter and a note at the foot are read. What is left out is listed with its pages, and what was taken for the number of a page with its text. Text that has no place in the order is read at the end of its page, and that
is said. Two pictures or drawings are the same, and are told once, only when what they draw is.

**It is read in the order that was found, not in that of the drawing.** A screen reader takes a mark as it comes. So the pieces of a paragraph, a cell or a heading are brought together in the order in which they are read, with the font, the
colour and the place that each had, and the rules between them go behind them. That is done only where the page stays the same: nothing passes over or under something else of another colour, nor anything that is transparent there, nor a pattern, letters with thick outlines, or a layer that is switched off. Elsewhere a mark ends where the next piece of text is not the next to be read, and some programs, such as Edge, read the last word before that border and the first after it as one; that is told as a doubt, with how many such places there are and on which pages. Should the tags of a file still give a worse order
than its content does, because much of it is drawn in one go and cannot be parted, or should so many of these places be left that it would be heard worse in some programs, no file is written and the reason is said.

**What [text](#output) gives of the new file** was the same to the last sign for 1,144 of 1,192 public files. Where signs stand close together or at different heights, `text` goes by the order in which they are drawn, and that is the order of reading now. So in the
other files a blank or the end of a line can be elsewhere (`dv .` becomes `dv.`), a sign such as a root can get a line of its own, and an accent that is drawn by itself can stand beside its letter and not on it. No letter is lost. In two of them a text that is drawn
twice is given twice.

**Blocks side by side**, such as two addresses, cards or the foot of an invoice, are read one after the other where the file draws them so. A table of words without lines looks the same when the file draws it column by column, and loses its rows
then; so the doubt `order` is told wherever lines of the sides stand level. Labels that end in a colon stay with the values in their line, and so do figures. Where the file draws those one side after the other, the lines are read across, which is told too.

**Words are parted by blanks.** Many programs, LaTeX among them, write no blanks and leave a gap instead. A screen reader that finds tags takes the characters as they come, and reads such a line as one word. So a blank is
put behind each word that has none. It draws nothing and takes no room, so all letters stay where they are; where that ends an array of strings, a viewer that rounds each letter to whole pixels can
draw a letter one pixel beside where it was. No blank is put into a word, beside another blank, or between Chinese or Japanese characters. The hyphen of a word that is broken at the end of a line is marked as one
that is there for the line only, with a soft hyphen as `ActualText`; one that belongs to the word stays.

**What a program cannot know it does not make up.** It is listed with a number, the page and the box, and stays open until it is answered:

| `kind` | open when |
|---|---|
| `title` | the file has no title, or one that a program put there, such as `Microsoft Word - draft3.doc`. The first heading is suggested |
| `lang` | the file does not say its language and the text is too short, or too mixed, to tell |
| `picture`, `drawing` | always, as nothing in the file says what a picture shows. An empty answer says that it is only decoration |
| `field` | a field of a form has no description, and no words beside it that end with a colon, such as `Your name:`, and are those of no other field. The boxes of one group need words for each. What stands beside it is suggested. A clear label is taken, and listed under `taken` |
| `note` | a note, a stamp or another annotation has no words. One that is hidden is not asked for; one that only paper shows is |

`--alt N=TEXT` answers number N. `--answers` takes what `--json` printed, with an `answer` in the entries of `open`, or a shorter file with the `input_sum` of it:
`{"input_sum": "...", "title": "...", "lang": "en", "alt": {"1": "...", "2": ""}}`. The numbers of a file stay the same whatever is answered. `"input_sum": null` says that you know which file they are for, as with `--alt`. `-` is standard input, also beside a
file that comes from there: then `--stdin-bytes` has the length of the answers and that of the file. An option goes before the file.

**Doubts can be accepted.** A person who has looked at them, or listened, adds `"accept": ["borders"]` to the file with answers, with the kinds of `doubts` that are fine as they are: these no longer make the status 6. They are still told.

**Answers are for one file.** `input_sum` says which one, and each entry of `open` has the page, the box and the sum of what it asks about. When the PDF has changed, an answer is taken only for the same thing at the same place;
the others are listed under `unused` with the reason, and so are the title and the language. A number that the file does not have is a mistake, and so are answers by number that do not say for which file they are: nothing is written then.

**Output.** What was put in, what is still open, what a checker for PDF/UA-1 refuses, and what a person has to look at: no program can tell whether the words of a picture are right, or whether a
line in bold is a heading. `--json` gives one object, or with several files `{"files":[...]}`:

| Field | |
|---|---|
| `input`, `output`, `pages`, `bytes_before`, `bytes`, `replaced`, `output_mark`, `notes` | as for [compress](#compress); without `-o` only `input`, `pages`, `bytes_before` and `notes` |
| `input_sum` | the file that was read, as one number, for `--answers` |
| `title`, `lang` | what the file says now; `null` when it is open |
| `title_from`, `lang_from` | `file`, `answer`, or for the language `text`: it was told from the words |
| `tags` | how many of each kind: `headings`, `paragraphs`, `lists`, `tables`, `figures`, `links`, `fields`, `notes` |
| `open` | what has to be answered: `kind`, `page`, `box`, `question`, and where there are any `number`, `sum`, `name` and `suggestion` |
| `taken` | fields that are described by the words beside them: `number`, `page`, `box`, `sum`, `name`, `words`. `--alt` with the number says something else |
| `refused` | what no answer mends: `reason`, `pages`, and `rule`, the clause of ISO 14289-1 by which a checker refuses the file; `null` when a checker lets it pass and a person would not |
| `left_out` | what is not read: `kind` and `pages`. `page_number` with its `texts`, one for each of the pages; `again` for a line, or the heads of a table that goes on, that was read on an earlier page, with its `text`; `picture_again`; `shape` for a few plain shapes that are taken for decoration; `artifact` for text that the file itself marks as decoration; `unseen` with its `texts` for text that nobody can see, such as white on white; `layer` for text on a layer that is switched off; `twice` for text that is drawn a second time where it stands, and is read once; `sign` with its `places`, a `page` and a `box` each, for what is drawn in a line of text and not written: a cross in a box, a minus, a decimal point, an arrow, a line through words |
| `unused` | answers that were not taken: `number` or `kind`, `answer`, `reason`. Of a file that has tags all are, without `--replace`, but for a title and a language that say what is there |
| `borders` | how often a paragraph, a cell or a heading goes on in another mark behind a blank, `in_line` or at the `line_end`, and the `pages` of the first. Some programs, such as Edge, drop the blank there and read two words as one |
| `texts_lost` | with `--replace`: how many texts that the file said in the place of others have no place any more |
| `descriptions_kept`, `descriptions_lost` | with `--replace`: how many of the descriptions that the file had are at their pictures again, and how many have none any more |
| `checker` | `passes`, `open` (it passes once the questions are answered), `refused`, or `unread`: a checker may let it pass, but some of its text cannot be read out |
| `look_at` | what a person has to look at, as sentences |
| `needs_review` | `true` while a question is open, a doubt is not accepted, an answer was not taken, or something is damaged or missing. It is all known before the new file gets its place. What only a checker refuses is no reason: nobody can answer that |
| `look` | all this once more for programs, one entry for each place, those with the `kind` `error` first: they make `needs_review`. See below |
| `accepted` | those of the `doubts` that the answers accept |
| `doubts` | where pdfblood is not certain, one word for each kind: `signs` (drawn in a line of text and not written), `cut` (a clip shows a part of some text or nothing, and all of it is heard), `raised` (figures that stand high or low behind others, so that 10² is heard as 102), `right_to_left`, `table` (lines in the columns of a table are not in it), `fields` (described by the words beside them), `heads` (a table without), `merged` (cells), `rows` (a table read row by row), `joined` (text that cannot be parted from other), `place` (text read last, or behind a table that goes on over pages and not before it), `order`, `words` (the file itself has blanks inside words, none between two in one string, or their letters from the end), `borders`, `numbers` (a line left out with the number of the page), `unread` (letters that nobody can tell), `shapes`, `lost` (descriptions of old tags that belong to nothing any more) |

The exit status is 6 while something is open or refused, and also when pdfblood is not certain: a field took the words beside it, a table has no heads or has merged cells, plain shapes or words with the number of a page were left out, the order of a page can be wrong, words can be heard in another way than they are read or run together, some text had
no place, an answer was not taken, a description was lost, or something is damaged or missing. The file is written all the same, to `-o`.

**`--draft FILE`** is where the new file goes while `needs_review` is `true`; then nothing is made at `-o`, and an older file there stays. `-` is standard output, with the report of `--json` on standard error. The report has `"draft": true`,
and its `output` is that place. A file that only a checker refuses goes to `-o` all the same, with the status 6: look at `checker`.

**Each entry of `look`** has `why`, `kind` (`error`, or `warning` for what is good to know), `code` (that of the message, for `other`, else `null`), `page` (`null` for the whole file), `in` (`page`, `field`, `note` or `file`) and `text`. Some have `number`, by which it is answered, `boxes` and `count`.
`name`, `suggestion` and `quotes` are the only ones with words of the file. `why` is one of these:

| `why` | What `tag` asks or is not certain of |
|---|---|
| `title`, `language`, `picture`, `drawing`, `field`, `note` | an open question, as in `open`, where the language is `lang` |
| `signs`, `cut`, `raised`, `right_to_left`, `table`, `fields`, `heads`, `merged`, `rows`, `joined`, `place`, `order`, `words`, `borders`, `numbers`, `unread`, `shapes`, `lost` | a doubt, for each of its pages. Those that the answers accept are warnings |
| `unused` | an answer that was not taken |
| `untagged` | a page without tags, as not all of it could be read |
| `wrong` | what is wrong with the tags that the file has already, without `--replace` |
| `other` | something is damaged or missing, as a message says too: no answer mends that |
| `headings`, `reading`, `descriptions`, `kept`, `decoration`, `told_language` | warnings: whether the headings are headings, the order of reading, the words for pictures, descriptions that were kept, pictures that are only decoration, and the language that was told from the words |

**Status 0 does not say that the file is accessible**, nor that the order, the headings, the tables and the words for the pictures are right: no program can tell. It says that nothing is open and that pdfblood has no doubt
of its own. Pages whose numbers were left out, and running heads that are read once, do not change it. Have somebody listen to the file.

The file says that it follows PDF/UA-1 only when `checker` is `passes`. That is what pdfblood expects of a checker, and it was wrong for 3 files in 100. A checker says little about what is heard: files with a bad order of reading
pass it too. Where it has to hold, ask the checker itself.

**Files that have tags** are left as they are: what is wrong with the tags is said, and with `-o` the file is copied. `--replace` takes them out and makes new ones: for
files whose tags are wrong, not for sound ones, which a person may have made with care. The descriptions of pictures stay with their pictures, and it is said how many there were.
What the file says in the place of its text (`ActualText`), the long forms of short ones (`E`) and the language of its parts stay where they were; what has no place any more is told.

**Fonts** decide often what a checker says. One that is not in the file, that lacks a glyph or whose widths are not those of the PDF is named with its pages; fonts are never replaced. Mended is what changes nothing
that is seen: a missing map from codes to letters where pdfblood can tell the letters, lists of glyphs that nobody needs, the second name of attached files, and metadata that is no XML.
The states of a field that are not shown now count too, such as the tick of an empty box. A PDF 2.0 is refused, as PDF/UA-1 ends with PDF 1.7.

**What cannot be tagged.** Pages without text, such as scans, need OCR first. Letters that are drawn as shapes, and fonts that do not say which letters they have, are named, and their pages get no tags that claim more
than there is. A page of a damaged file that could be read only in part gets no tags at all, which is said with its number. When that is so for all pages with text, no file is written. Signed files are refused, because their signatures would not hold: `--break-signatures` goes on all the same. A file with a password needs it, and keeps it.

## from-html

`pdfblood from-html invoice.html -o invoice.pdf` makes a PDF from a page of HTML and CSS: invoices, reports, letters, tickets. There is no
browser in it and it runs no scripts. What a page shows only with scripts is not there; `<noscript>` is shown.

- `FILE` is a page, or `-` for standard input. `-o -` writes to standard output. An output that exists is replaced only with `--force`.
- `--paper` is `A3`, `A4`, `A5`, `A6`, `letter`, `legal` or a size such as `210mmx297mm`; `--landscape` turns it; `--margin` takes one to four
  lengths, as in CSS (`20mm`, `'20mm 15mm'`). They win over the `@page` rules of the page. Without them and without `@page`, the paper is A4 with
  margins of about a centimetre. As in browsers, the area for the text counts in whole points: paper that is not chosen in `@page` is rounded up and its
  margins down, so `--margin 1cm` leaves 28 points.
- `--scale` prints the content larger or smaller, from 0.1 to 2, as in Puppeteer: `--scale 0.8` leaves room for a quarter more on each line. The margins, their boxes in
  `@page` and the header and footer keep their size.
- `--header` and `--footer` name files with a piece of HTML that stands at the top and at the foot of every page, over the margins, as the templates of Puppeteer do. Elements with the class
  `pageNumber`, `totalPages`, `title` or `date` are filled in; the date is written as 2027-01-31. The two stand 15 points from the edge of the paper, over its whole width, and what is higher than
  the margin covers the page, so give a `--margin` that is large enough. Text in them has a size of one pixel until a `font-size` says something else. Styles of the page do not
  count in them, their own `<style>` does. Where CSS is enough, `@page { @bottom-right { content: counter(page) " / " counter(pages) } }` does the same without a file.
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

- Media queries see a printer: `print` holds, `screen` and `hover` do not, and their size is that of the whole sheet, A4 or `--paper`: 794 pixels
  across for A4. `--margin` is taken off it. This is what Puppeteer and Playwright do; `chrome --print-to-pdf` takes margins of its own off first, and `--margin 0.4in` gives its 720 pixels.
  What `@page` says about the paper comes too late for them, as in browsers. `vw` and `vh` are parts of the area of the first page.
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
- Formulas in MathML are set in a simple way: fractions, raised and lowered signs and tables stand as they should, but no line stands over what is under a root,
  the figure of a root such as 3 stands behind it, and brackets do not grow. A warning says so, and the exit status is 6.
- `hyphens: auto` is the same as `manual`: a word is cut only at a soft hyphen. An `@import` counts only before all other rules, as in browsers.
- `<progress>` and `<meter>` are drawn as bars, with `accent-color`, `appearance: none` and the `::-webkit-` names of their parts.
- Fields and buttons of forms are printed with what stands in them, as browsers show them; they cannot be filled in in the PDF. Dates in fields are printed as the page writes them.
- A table of thousands of rows is laid out and written some hundred rows at a time, so a list of 100,000 rows takes some 70 MB of memory where one of 10,000 takes 35. The widths of the
  columns still go by all of its rows. This needs one body (`<tbody>`) with most of the page in it. A page is laid out as a whole, with the same result and more memory, when it is tagged, or has links to places in itself,
  counters, container queries, selectors such as `:has()` that look further, a style sheet behind the table, or a table that is not the same all the way down.
- Some long documents take more memory with the programs for Linux since 0.8.0, and 8 % less time of the processor: one of 201 pages takes 55 MB, where 0.7.1 took 46. They keep up to 8 MB of what a page
  has freed for the next one, where it was 4. A plain table of 34,000 rows takes as much as before, 36 MB.
- `subgrid` in both directions, one inside the other, with gaps and names of its own. The names of areas of the grid around are not known in it.
- Container queries: `@container` with the width, the height and the shape of a box with `container-type`, with names, and `cqw`, `cqh` and the like. Conditions on a style (`style(...)`) hold nowhere, which is said.
- `-webkit-text-stroke` draws a line along the edges of letters, and with clear letters the line alone; they stay text.
- `background-clip: text` shows a background in the letters alone, with `color: transparent` or `-webkit-text-fill-color: transparent`; the words can be found and copied like any others.
- `-webkit-line-clamp` ends a text after some lines with an ellipsis, in the form that browsers know: `display: -webkit-box; -webkit-box-orient: vertical; overflow: hidden`.
- Colours in every form of CSS Color 4 and 5: `oklch()`, `lab()`, `color(display-p3 ...)` and the other spaces, colours made from another one (`rgb(from var(--brand) r g b / 50%)`), `color-mix()` in all spaces and ways round
  the hues, `contrast-color()`. They end up in sRGB; what it cannot show is cut off, channel by channel, as browsers do on such a screen. A gradient that names a space (`in oklab`)
  is mixed in sRGB all the same, as browsers do on paper; only a hint for the middle (`red, 30%, blue`) is worked out in that space.
  The functions `round()`, `mod()`, `rem()`, `abs()`, `sign()`, `pow()`, `sqrt()`, `hypot()`, `exp()`, `log()` and those of angles count in lengths as well.
- `filter` with `grayscale()`, `sepia()`, `saturate()`, `hue-rotate()`, `invert()`, `brightness()`, `contrast()`, `opacity()`, `drop-shadow()` and `blur()`, and a `<filter>` of an SVG in the page (`url(#...)`), on boxes and in
  drawings. Text under changes of colour and shadows stays text, and pictures keep their data, also where a `<filter>` does no more than that: `feColorMatrix`, `feComponentTransfer`, a flood in the shape of the drawing. A shadow has the
  shape of all that is painted, letters and clear parts of pictures too, and is a picture of its own in which no text is found.
  What goes through any other `<filter>` becomes a picture of 150 dots to the inch or more, which is said. Words that can still be read in it are its text: they can be found and copied, and a tagged file has them in its structure.
  Words are as good as not blurred up to a fiftieth of the size of their letters, whatever makes them larger on the page; `blur()` always counts. What lies outside of the area of a `<filter>` is cut off, as in browsers, and words there stand
  nowhere, which is said. Words that are blurred, covered or made clear stand nowhere: not in the text, the bookmarks, the structure or the words of a link. A tagged file has a figure there that says "Content that is blurred or covered", and a note says so. Where a
  filter covers a part only, nobody can say what is still to be read: then the words are left out as well, with a warning and status 6.
  Where words cannot be seen in such a picture although no filter blurs, covers, moves or cuts them off, that is said with status 6. Words in an SVG picture (`<img>`) that are cut off by an area, `overflow` or `object-fit` are not to be
  seen, but are still in the text.
  A page made of hundreds of large shadows gets coarser ones, and in the end some are left out, which is said. Shadows of letters are never coarse: a page of text in a shadow takes some 0.3 MB and 50 ms, and after some 50 such pages the rest
  of the text has none, which is said too. When there is too much of it, what is blurred or covered gets coarser and is then left out, with a warning and status 6, and is never shown as it is; what can be read is shown without the filter, with
  a note. Steps of a `<filter>` that make noise, light and distortions are not drawn, which is said, with status 6 when words may be lost by that. Pictures in CMYK keep their colours, which is said as well.
- `mask` and its parts, also with the prefix `-webkit-`: icons that are a colour seen through a picture, texts that fade out, borders with a gradient, and a `<mask>` of the page. With `mask-composite: exclude` a layer
  is cut out of the one below, as browsers show it and not as Chromium prints it.
- Not supported: scripts, frames, `backdrop-filter`, `background-blend-mode`, pictures as borders. The readings of
  `<ruby>` stand after their characters.

**Fonts.** TrueType and OpenType files, collections, variable fonts, WOFF and WOFF 2, from `@font-face` or installed on the computer. The PDF holds
only the letters it uses. A small font for Latin, Greek and Cyrillic, with some signs, is part of the program, for computers without fonts. The
installed fonts decide how a page without `@font-face` looks, so set `PDFBLOOD_FONTS` to a folder to use that one and nothing else: the output is then
the same on every computer.

`serif`, `sans-serif` and `monospace` are the fonts that Chrome takes: Times New Roman and Arial, or fonts of the same widths, and on Linux for
`monospace` the one that the rules of fontconfig name; on a Mac Times, Helvetica and Menlo; on Windows Times New Roman, Arial and Consolas.
Installed fonts are those of all users and those that you installed for yourself.

- Ligatures, kerning, marks and text to the left work as in browsers for Latin, Greek, Cyrillic, Armenian, Georgian, Hebrew, Arabic, Chinese,
  Japanese, Korean, the scripts of India (Devanagari, Bengali, Gurmukhi, Gujarati, Oriya, Tamil, Telugu, Kannada, Malayalam) and a few more.
  The scripts of India are compared with what HarfBuzz makes of real text, and nobody who reads them has looked at the pages yet: if you do,
  [tell us what is wrong, or that it is right](https://github.com/ohernandezdev/pdfblood/issues/new?template=letters.yml).
  Thai and Lao break only at spaces. Text in another script, such as Khmer or Burmese, is set with its letters perhaps in the wrong places; a
  warning says so, and the exit status is then 6.
- Arabic letters need a font that joins them the OpenType way. One that has only the tables of Apple, such as Geeza Pro of macOS, is passed
  over for the next font that can; where there is none, the letters stand alone and a message says so.
  The same goes for the scripts of India. Of a font that has both kinds of tables we take those of OpenType, where Chrome takes those of Apple: its
  letters can then have other forms.
- Lines end where Chromium ends them. Chinese, Japanese and Korean text is justified between its signs, and full-width punctuation side by side is
  drawn together. `hyphens: auto` adds no hyphens; soft hyphens work.
- Ideographs that the fonts of the page lack are in a font for the region of the text, by its `lang`: Japan, Korea, Taiwan and Hong Kong, or mainland China.
  Without `lang`, kana or hangul in the same paragraph tell it. Give Japanese and traditional Chinese a `lang`, for the same sign looks different there.
- A character that no font has is said and shown as an empty box; the exit status is then 6.
- Underlines leave out the places where letters reach through them.
- Not supported: emoji drawn with gradients (COLR version 1), `text-decoration-skip-ink`.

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

**For archives.** `--pdf-a KIND` makes a PDF/A (ISO 19005-2 and -3), the kind of PDF that many archives and public offices ask for: it holds all that it needs to look the same later.

| | |
|---|---|
| `2b`, `3b` | the page looks the same |
| `2u`, `3u` | and all text can be read out as Unicode, which is so in every PDF that pdfblood makes from HTML |
| `2a`, `3a` | and it has the structure of the page, as with `--tagged`. A missing language or `alt` is said, and does not stop it |

The parts 2 and 3 differ in one thing: only a 3 can hold other files. `--pdf-ua` can stand beside any kind. The colours are those of sRGB, for which a profile is in the file; a JPEG in the inks of a press (CMYK) is
brought to sRGB by formula. The same page gives the same bytes each time, so there is no date of making in it.

A page that has what the standard forbids is refused with status 4, each thing with its page and line, and nothing is written: a character that no font has, a font that must not be embedded, or not in part, paper of more than
5.08 m, an address, an `alt` or an `aria-label` of more than 32,767 bytes in the file (some 16,000 characters that are not ASCII), boxes with `overflow: hidden` or `transform` more than 28 deep in one another, and in `2a` and `3a` a sign of an icon font without `aria-hidden="true"`.
Shadows with a blur make the file larger, for they need finer pictures there.

In our tests veraPDF, a free program that checks PDF/A, passed each file that pdfblood made this way. No other program of this kind was asked, and an archive or an office can have rules of its own.

The libraries have all this too, and [attachments](#attachments): see [Python](python.md#archives-electronic-invoices-and-files-inside-a-pdf) and [Node.js, browsers and Workers](node.md#archives-electronic-invoices-and-files-inside-a-pdf).

**Files inside, and electronic invoices.** `--attach FILE` puts a file into the PDF, and can be given again. `--attach-name`, `--attach-type` (`text/csv`) and `--attach-relation` belong to the `--attach` before them. The relation says what
the file is to the page: `data` that it shows, its `source`, an `alternative` to it, a `supplement`, or `unspecified`, the default.

`--invoice FILE.xml` makes an invoice for people and programs in one, for Factur-X and ZUGFeRD, also with the XRechnung profile: the page, and the same invoice as XML in the syntax CII (UN/CEFACT Cross Industry Invoice). The profile is read
from the XML: `MINIMUM`, `BASIC WL`, `BASIC`, `EN 16931`, `EXTENDED` or `XRECHNUNG`. The name inside (`factur-x.xml`, `xrechnung.xml`), the relation and the metadata follow from it. The PDF is a PDF/A-3b, or what `--pdf-a` says.
pdfblood does not make the XML; the program that writes your invoices does. XML in UBL, ZUGFeRD 1 and 2.0, XML that is not well-formed, and elements that are not in the name space of the standard are refused with status 4.

Two things are looked at, and what is found is a warning each, before all others, with exit status 6; the PDF is written.

- **The page and the XML.** The number, the date, the totals with and without tax, the tax, what is to be paid, the rates and the currency of the XML have to stand on the page, in any of the usual ways to write them
  (`1.234,50 €`, `EUR 1,234.50`, `5. März 2026`). `the page and the invoice do not agree: the total with tax is 529.87 in the XML, and does not stand on the page`. A date with day and month exchanged is told.
  Where the page writes one of these amounts with its cents, a whole number counts as another only with the currency beside it or a dash for the cents (`1.416 €`, `1.416,-`): the 1416 of a line
  number is no total. On a page that writes none of them with cents any whole number counts, and one that means something else can hide a wrong amount.
  Two things may be right, so they are notes and leave the status at 0: a date that can be read both ways, and an XML that says that nothing is left to pay when the page shows no `0.00`: such an invoice may be paid already, or the XML is wrong. When the page names an account, the IBAN of the XML has to be on it. Words in pictures and drawings are not read. A value that stands on the page by chance, in another place, counts as found.
- **The XML and its profile.** What the profile asks for and the XML lacks, sums that do not add up, and tax numbers that a kind of tax asks for: some 90 of the rules that EN 16931, Factur-X and XRechnung publish, each with its name, such as `BR-CO-10`, and the line in the XML.
  **This is no full check.** The order of the elements, the lists of codes, the sums of the profile EXTENDED and further rules are not looked at, so pdfblood never calls an invoice valid; it says how many rules it looked at. A validator of the network or the office that takes the invoice has the last word.

**`--draft FILE`** is where the PDF goes when one of these two has found something; then nothing is made at `-o`, and an older file there stays. `-` is standard output. A page without `--invoice` takes no `--draft`: what it lacks, such as a picture, is told and makes no draft.

`--json` has the same under `invoice`: `profile`, `file`, `number`, `date`, `currency`, `total`, `due`, `rules` (how many were looked at), `broken` (`rule`, `text`, `line`, `count`) and `differs`. `needs_review` is `true` when there is one of them, and `look` has an entry for each, and for what may be right, with `why`, `kind`, `code`, `page`, `in` and `text` as for [tag](#tag). A draft has `"draft": true`, and `output` is its place.
When the PDF goes to standard output, the report is a line on standard error.

| `why` | What does not agree in an invoice |
|---|---|
| `differs` | the page does not show what the XML says |
| `broken` | the XML breaks a rule |
| `other` | there is more of both than is listed |
| `unsure` | a warning: a date that can be read both ways, or nothing left to pay where the page shows no `0.00` |
| `unchecked` | a warning: what was not looked at in this invoice, or a relation that the standard does not want |

**Notes and exit status.** What a page asks for and cannot have is said on standard error, once for each thing, with the file and the line. A `note`
is about something that only looks different, such as an unknown property. A `warning` means that something is missing from the output, such as a
picture that cannot be read; the PDF is written all the same and the exit status is 6. When nothing can be made, no file is left behind.
